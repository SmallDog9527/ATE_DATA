"""
芯片 Agent - 主入口
模块化结构：UI / Agent / TMS 分离
"""
import os
import sys
import json
import time
import hashlib
from urllib.parse import urlparse

# ── 确保项目根在 sys.path（兼容 PyInstaller 冻结环境）──────────────────
if getattr(sys, 'frozen', False):
    # PyInstaller: sys._MEIPASS 指向临时解压目录，包含 routes/ services/ 等
    if sys._MEIPASS not in sys.path:
        sys.path.insert(0, sys._MEIPASS)
    _PROJECT_ROOT = sys._MEIPASS
else:
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)

import asyncio
from fastapi import FastAPI, File, UploadFile, Form, Request, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse, Response, HTMLResponse
from fastapi.staticfiles import StaticFiles
import httpx
import websockets

from runtime_config import APP_VERSION, BACKEND_HOST, BACKEND_PORT, DSH_HTTP_URL, DSH_WS_URL, WORKSPACE_DIR
from services import user_isolation

from routes.agent import router as agent_router
from routes.tms import router as tms_router
from routes.chat_dsh import router as chat_dsh_router
from routes.programs import router as programs_router
from routes.projects import router as projects_router
from routes.config import router as config_router
from routes.ocr import router as ocr_router
from routes.document import router as document_router
from routes.test_program import router as test_program_router
from routes.export import router as export_router
from routes.mail import router as mail_router

app = FastAPI(title="芯片 Agent")

# ── CORS：收紧为仅允许 localhost ──────────────────────────────────────────
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if ALLOWED_ORIGINS.strip() == "*" else [o.strip() for o in ALLOWED_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)

# ── 基础鉴权中间件（通过 AGENT_API_KEY 环境变量启用；不设置则跳过）─────────
API_KEY = os.environ.get("AGENT_API_KEY", "").strip()
# 不需要鉴权的路径（健康检查、前端页面、静态资源）
_PUBLIC_PATHS = {"/api/health", "/", "/index.html"}

@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    # 公开路径直接放行
    path = request.url.path
    if path in _PUBLIC_PATHS or path.startswith("/assets/"):
        return await call_next(request)
    # 未配置 API Key → 不启用鉴权（开发/桌面模式）
    if not API_KEY:
        return await call_next(request)
    # 校验 X-API-Key header 或 api_key query
    provided = request.headers.get("X-API-Key", "") or request.query_params.get("api_key", "")
    if provided != API_KEY:
        return JSONResponse({"error": "Unauthorized", "hint": "缺少或错误的 X-API-Key"}, status_code=401)
    return await call_next(request)

# ── 简单速率限制（按 IP，滑动窗口）────────────────────────────────────────
_rate_limit_buckets: dict[str, list[float]] = {}
RATE_LIMIT_WINDOW = 60  # 秒
RATE_LIMIT_MAX = 30     # 每窗口最大请求数

@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    # 本地 dsh 引擎 RPC 代理不参与限速：桌面单机版，前端会高频调用
    # /dsh/api/settings.describe 等引擎方法（页面加载 + 重试 + 轮询），
    # 若计入写操作限流会误报 429。
    if request.url.path.startswith("/dsh/"):
        return await call_next(request)
    # 仅对写操作限速
    if request.method not in ("POST", "PUT", "DELETE"):
        return await call_next(request)
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    bucket = _rate_limit_buckets.get(ip, [])
    # 清理过期记录
    bucket = [t for t in bucket if now - t < RATE_LIMIT_WINDOW]
    if len(bucket) >= RATE_LIMIT_MAX:
        return JSONResponse({"error": "Too Many Requests", "retry_after": RATE_LIMIT_WINDOW}, status_code=429)
    bucket.append(now)
    _rate_limit_buckets[ip] = bucket
    # 桶按 IP 累积、键从不删除会缓慢增长；超过阈值时清掉所有已过期的键
    if len(_rate_limit_buckets) > 256:
        for _k in [k for k, v in _rate_limit_buckets.items()
                   if not [t for t in v if now - t < RATE_LIMIT_WINDOW]]:
            _rate_limit_buckets.pop(_k, None)
    return await call_next(request)

# 注册路由
app.include_router(agent_router)
app.include_router(tms_router)
app.include_router(chat_dsh_router)
app.include_router(programs_router)
app.include_router(projects_router)
app.include_router(config_router)
app.include_router(ocr_router)
app.include_router(document_router)
app.include_router(test_program_router)
app.include_router(export_router)
app.include_router(mail_router)

# ── 前端诊断日志（临时排查用）────────────────────────────────────────────
_DIAG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "home", "logs")
_DIAG_MAX_BYTES = 20 * 1024 * 1024      # 单文件上限 20MB，超过则轮转
_DIAG_MAX_ENTRIES = 5000                # 单次请求最多接收的条目数


@app.post("/api/diag/log")
async def diag_log(request: Request):
    """接收前端 diag 模块的日志条目，追加到 home/logs/frontend-diag-<日期>.jsonl"""
    try:
        body = await request.json()
        entries = body.get("entries", []) if isinstance(body, dict) else []
        tag = str(body.get("tag", "log"))[:32] if isinstance(body, dict) else "log"
        # 单次上限：防止一次请求写入超大内容
        if isinstance(entries, list) and len(entries) > _DIAG_MAX_ENTRIES:
            entries = entries[-_DIAG_MAX_ENTRIES:]
        os.makedirs(_DIAG_DIR, exist_ok=True)
        path = os.path.join(_DIAG_DIR, f"frontend-diag-{time.strftime('%Y%m%d')}.jsonl")
        # 体积上限：超过阈值轮转为 .1（只保留一代），避免长期运行吃满磁盘
        try:
            if os.path.exists(path) and os.path.getsize(path) > _DIAG_MAX_BYTES:
                os.replace(path, path + ".1")
        except OSError:
            pass
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"tag": tag, "at": time.strftime("%H:%M:%S"), "entries": entries}, ensure_ascii=False) + "\n")
        return {"ok": True, "written": len(entries) if isinstance(entries, list) else 0}
    except Exception as e:  # 日志通道失败绝不影响主流程
        return {"ok": False, "error": str(e)}


# 静态文件（前端构建产物）—— 兼容 PyInstaller 冻结环境
if getattr(sys, 'frozen', False):
    _FRONTEND_BASE = os.path.join(sys._MEIPASS, 'frontend', 'dist')
else:
    _FRONTEND_BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "dist")
FRONTEND_DIST = _FRONTEND_BASE if os.path.exists(_FRONTEND_BASE) else ""
if FRONTEND_DIST:
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="assets")


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "chipagent-backend", "version": APP_VERSION}


@app.post("/api/auth/session")
async def create_ate_auth_session(request: Request):
    """Exchange a valid ATE Bearer JWT for an HttpOnly ChipAgent session cookie."""
    token = request.headers.get("authorization", "") or request.headers.get("x-ate-token", "")
    if not token:
        try:
            body = await request.json()
            if isinstance(body, dict):
                token = str(body.get("token") or "")
        except Exception:
            token = ""
    user = user_isolation.verify_ate_bearer_token(token)
    if not user:
        return JSONResponse({"error": "Invalid or expired ATE access token"}, status_code=401)
    ws = user_isolation.get_user_workspace(user["user_key"])
    user_isolation.get_user_projects_dir(user["user_key"])
    cookie_val = user_isolation.sign_session_cookie(user)
    resp = JSONResponse({
        "ok": True,
        "user": user,
        "workspace": str(ws).replace("\\", "/"),
    })
    resp.set_cookie(
        key=user_isolation.SESSION_COOKIE_NAME,
        value=cookie_val,
        path="/",
        httponly=True,
        samesite="lax",
        max_age=86400,
    )
    return resp


@app.post("/api/auth/logout")
async def clear_ate_auth_session():
    """Clear the ChipAgent ATE session cookie."""
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(key=user_isolation.SESSION_COOKIE_NAME, path="/")
    return resp


@app.get("/api/paths")
async def paths(request: Request, project: str = ""):
    """Return the authenticated user's isolated workspace or project directory for DSH cwd."""
    user = user_isolation.resolve_user_from_connection(request)
    if not user:
        return JSONResponse({"error": "ATE authentication required"}, status_code=401)
    user_key = user["user_key"]
    token = user_isolation.set_active_user_key(user_key)
    try:
        ws = str(user_isolation.get_user_workspace(user_key))
        user_isolation.get_user_projects_dir(user_key)
        if project:
            try:
                from services import project_service

                base = project_service.get_project_workspace(project)
                if base and user_isolation.is_user_cwd(base, user_key):
                    ws = base
            except Exception:
                pass
        try:
            os.makedirs(ws, exist_ok=True)
        except Exception:
            pass
        return {
            "workspace": ws.replace("\\", "/"),
            "project_root": _PROJECT_ROOT.replace("\\", "/"),
            "user_key": user_key,
            "username": user.get("username", ""),
        }
    finally:
        user_isolation.reset_active_user_key(token)


# ─── /dsh 反向代理 → DSH web 后端 (127.0.0.1:5175) ──────────────────────────
# 生产模式下前端请求 /dsh/api/* 需要转发到 dsh web 进程
DSH_BACKEND = DSH_HTTP_URL
_DSH_PARSED = urlparse(DSH_BACKEND)
_DSH_AUTHORITY = _DSH_PARSED.netloc or "127.0.0.1:5175"
_HOP_BY_HOP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "content-length",
}

# ── dsh 0.1.5+ 的 /api 浏览器鉴权：后端代理需要持有会话 cookie ──────────────
# 0.1.5 起 dsh 的 /api 一律要求“浏览器认证”：引擎启动时打印带一次性 token 的 URL，
# 用该 token 请求 GET / 会下发 authority 绑定的会话 cookie，之后所有 /api 请求必须携带它。
# 我们是服务端代理（没有浏览器 cookie jar），因此由 Electron 主进程从引擎 stdout 解析
# token、完成 token→cookie 交换，再把 cookie 交给这里保存，供 HTTP / WS 代理复用。
# 旧版（<=0.1.1-rc.2）没有这个机制，此时 _DSH_AUTH_COOKIE 为 None，代理行为与从前一致。
_DSH_AUTH_COOKIE: str | None = None


@app.post("/api/dsh/auth")
async def dsh_auth_register(request: Request):
    """接收 Electron 转交的引擎会话 cookie（dsh >= 0.1.5 的 /api 鉴权凭据）。

    仅接受本机回环来源；cookie 为空表示引擎未启用鉴权，清空即可。
    """
    global _DSH_AUTH_COOKIE
    client_host = request.client.host if request.client else ""
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="仅允许本机调用")
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    cookie = str(payload.get("cookie") or "").strip()
    if not cookie:
        _DSH_AUTH_COOKIE = None
        return {"ok": True, "cleared": True}
    # 只保留 name=value，丢掉 Path/HttpOnly 等属性 —— 转发时按 Cookie 头使用。
    _DSH_AUTH_COOKIE = cookie.split(";", 1)[0].strip()
    return {"ok": True, "cookieName": _DSH_AUTH_COOKIE.split("=", 1)[0]}


@app.get("/dsh/web")
async def dsh_web_open():
    """打开 dsh 原生 Web 界面：带上会话 cookie 并跳转到引擎根地址。

    浏览器 cookie 不区分端口，这里以 host-only cookie 形式下发，页面跳到
    127.0.0.1:5175 后浏览器会自动带上，因此原生界面无需再手工粘贴 token。
    """
    from fastapi.responses import RedirectResponse
    response = RedirectResponse(url=f"{DSH_BACKEND}/", status_code=303)
    if _DSH_AUTH_COOKIE:
        response.set_cookie(
            key=_DSH_AUTH_COOKIE.split("=", 1)[0],
            value=_DSH_AUTH_COOKIE.split("=", 1)[1] if "=" in _DSH_AUTH_COOKIE else "",
            path="/",
            httponly=True,
            samesite="lax",
        )
    return response


def _rewrite_dsh_create_cwd(payload: dict, user_key: str) -> bool:
    """Force session/create cwd inside the authenticated user's isolated workspace."""
    changed = False
    target = payload.get("payload", {}).get("args", payload) if isinstance(payload.get("payload"), dict) else payload
    if isinstance(target, dict):
        req_obj = target.get("request") if isinstance(target.get("request"), dict) else target
        cwd = req_obj.get("cwd")
        if not cwd or not user_isolation.is_user_cwd(cwd, user_key):
            req_obj["cwd"] = str(user_isolation.get_user_workspace(user_key)).replace("\\", "/")
            changed = True
    return changed


def _filter_dsh_response_payload(
    method_norm: str, resp_json: object, user_key: str, user_id: object = None, register_new: bool = False
) -> tuple[object, bool]:
    """Enforce per-user session and provider catalog isolation on DSH RPC responses."""
    modified = False
    value_holder = None
    if isinstance(resp_json, dict) and isinstance(resp_json.get("result"), dict) and "value" in resp_json["result"]:
        value_holder = resp_json["result"]
    if method_norm in ("session/list", "session/search"):
        if value_holder is not None:
            val = value_holder.get("value")
            if isinstance(val, dict) and isinstance(val.get("items"), list):
                val["items"] = user_isolation.filter_session_list(val["items"], user_key)
                modified = True
            elif isinstance(val, list):
                value_holder["value"] = user_isolation.filter_session_list(val, user_key)
                modified = True
        elif isinstance(resp_json, list):
            resp_json = user_isolation.filter_session_list(resp_json, user_key)
            modified = True
    if user_id is not None and method_norm in ("session/modelCatalog", "llm/listProviders", "settings/describe"):
        resp_json, cat_modified = user_isolation.filter_provider_catalog_payload(method_norm, resp_json, user_id)
        modified = modified or cat_modified
    if register_new or method_norm in ("session/create", "session/fork"):
        for sid in user_isolation.extract_session_ids(resp_json):
            if user_isolation.get_session_owner(sid) is None:
                user_isolation.register_session_owner(sid, user_key)
    return resp_json, modified


def _collect_dsh_target_session_ids(method_norm: str, req_json: object, query_sid: str = "") -> set[str]:
    """Collect session IDs referenced by an incoming DSH RPC request."""
    sids = user_isolation.extract_session_ids(req_json) if req_json is not None else set()
    if query_sid:
        sids.add(query_sid)
    if method_norm.startswith("commands/") and isinstance(req_json, dict):
        args = req_json.get("payload", {}).get("args", req_json) if isinstance(req_json.get("payload"), dict) else req_json
        if isinstance(args, dict):
            aid = args.get("agentId")
            if isinstance(aid, str) and aid.strip():
                sids.add(aid.strip())
    return sids


@app.api_route("/dsh/api/{method:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def dsh_proxy(method: str, request: Request):
    user = user_isolation.resolve_user_from_connection(request)
    if not user:
        return JSONResponse({"error": "ATE authentication required"}, status_code=401)
    user_key = user["user_key"]
    method_norm = method.strip("/")
    target_url = f"{DSH_BACKEND}/api/{method}"
    headers = {
        key: value for key, value in request.headers.items()
        if key.lower() not in _HOP_BY_HOP_HEADERS and key.lower() != "host"
    }
    headers["origin"] = f"{_DSH_PARSED.scheme}://{_DSH_AUTHORITY}"
    headers["host"] = _DSH_AUTHORITY
    if _DSH_AUTH_COOKIE:
        headers["cookie"] = _DSH_AUTH_COOKIE

    body = await request.body()
    req_json = None
    if body:
        try:
            req_json = json.loads(body)
        except Exception:
            req_json = None

    if method_norm == "session/create" and isinstance(req_json, dict):
        if _rewrite_dsh_create_cwd(req_json, user_key):
            body = json.dumps(req_json, ensure_ascii=False).encode("utf-8")
            headers["content-type"] = "application/json"
    elif method_norm != "session/create":
        req_sids = _collect_dsh_target_session_ids(method_name=method_norm, req_json=req_json, query_sid=request.query_params.get("sessionId", "").strip()) if False else _collect_dsh_target_session_ids(method_norm, req_json, request.query_params.get("sessionId", "").strip())
        for sid in req_sids:
            if not user_isolation.is_session_owned_by(sid, user_key, None):
                return JSONResponse({"error": "Forbidden: session belongs to another user"}, status_code=403)
        req_provider = user_isolation.extract_requested_provider(req_json)
        if req_provider and not user_isolation.is_provider_allowed_for_user(req_provider, user.get("id")):
            return JSONResponse({"error": "Forbidden: provider configuration belongs to another user"}, status_code=403)

    query = request.url.query
    if query:
        target_url += "?" + query
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.request(
                request.method, target_url,
                headers=headers, content=body,
            )
        content = resp.content
        response_headers = {
            key: value for key, value in resp.headers.items()
            if key.lower() not in _HOP_BY_HOP_HEADERS
        }
        ctype = resp.headers.get("content-type", "")
        if "json" in ctype.lower() and content:
            try:
                resp_json = json.loads(content)
                resp_json, modified = _filter_dsh_response_payload(
                    method_norm,
                    resp_json,
                    user_key,
                    user_id=user.get("id"),
                    register_new=(method_norm in ("session/create", "session/fork")),
                )
                if modified:
                    content = json.dumps(resp_json, ensure_ascii=False).encode("utf-8")
                    response_headers = {
                        key: value for key, value in response_headers.items()
                        if key.lower() not in ("content-length", "content-encoding")
                    }
            except Exception:
                pass
        return Response(
            content=content,
            status_code=resp.status_code,
            headers=response_headers,
            media_type=resp.headers.get("content-type"),
        )
    except httpx.ConnectError:
        return JSONResponse({"error": "DSH backend not started"}, status_code=502)
    except Exception as e:
        return JSONResponse({"error": f"DSH proxy error: {e}"}, status_code=502)


# ─── /dsh WebSocket reverse proxy (events.mux, remote.mux) ──────────────────
_DSH_WS = DSH_WS_URL


@app.websocket("/dsh/api/{path:path}")
async def dsh_ws_proxy(websocket: WebSocket, path: str):
    """Forward authenticated user WebSocket frames to DSH with session ownership filtering."""
    user = user_isolation.resolve_user_from_connection(websocket)
    if not user:
        await websocket.close(code=4401, reason="ATE authentication required")
        return
    user_key = user["user_key"]
    user_id = user.get("id")
    pending_ws_methods: dict[str, str] = {}

    query = websocket.url.query
    target = f"{_DSH_WS}/api/{path}" + (f"?{query}" if query else "")
    requested_protocols = [
        item.strip() for item in websocket.headers.get("sec-websocket-protocol", "").split(",")
        if item.strip()
    ]
    try:
        upstream = await websockets.connect(
            target,
            origin=f"{_DSH_PARSED.scheme}://{_DSH_AUTHORITY}",
            subprotocols=requested_protocols or None,
            open_timeout=10,
            close_timeout=5,
            max_size=None,
            additional_headers=({"Cookie": _DSH_AUTH_COOKIE} if _DSH_AUTH_COOKIE else None),
        )
    except Exception:
        await websocket.close(code=1011, reason="DSH WS unreachable")
        return
    await websocket.accept(subprotocol=getattr(upstream, "subprotocol", None))

    async def client_to_up():
        try:
            while True:
                event = await websocket.receive()
                if event["type"] == "websocket.disconnect":
                    return
                if event.get("text") is not None:
                    text = event["text"]
                    try:
                        frame = json.loads(text)
                    except Exception:
                        frame = None
                    if isinstance(frame, dict):
                        method_name = str(frame.get("method") or "").strip("/")
                        rpc_id = frame.get("rpcId")
                        if method_name == "session/create":
                            if _rewrite_dsh_create_cwd(frame, user_key):
                                text = json.dumps(frame, ensure_ascii=False)
                        else:
                            req_sids = _collect_dsh_target_session_ids(method_name, frame)
                            unauthorized = [
                                sid for sid in req_sids
                                if not user_isolation.is_session_owned_by(sid, user_key, None)
                            ]
                            req_provider = user_isolation.extract_requested_provider(frame)
                            provider_forbidden = bool(
                                req_provider and not user_isolation.is_provider_allowed_for_user(req_provider, user_id)
                            )
                            if unauthorized or provider_forbidden:
                                if rpc_id is not None:
                                    err_msg = (
                                        "Provider configuration belongs to another user"
                                        if provider_forbidden
                                        else "Session belongs to another user"
                                    )
                                    await websocket.send_text(json.dumps({
                                        "type": "rpc-response",
                                        "rpcId": rpc_id,
                                        "result": {
                                            "ok": False,
                                            "error": {
                                                "code": "FORBIDDEN",
                                                "message": err_msg,
                                            },
                                        },
                                    }))
                                continue
                        if rpc_id is not None and method_name:
                            pending_ws_methods[str(rpc_id)] = method_name
                    await upstream.send(text)
                elif event.get("bytes") is not None:
                    await upstream.send(event["bytes"])
        except (WebSocketDisconnect, websockets.ConnectionClosed):
            return

    async def up_to_client():
        try:
            async for msg in upstream:
                if isinstance(msg, str):
                    try:
                        frame = json.loads(msg)
                    except Exception:
                        frame = None
                    if isinstance(frame, dict):
                        rpc_id = frame.get("rpcId")
                        rpc_method = pending_ws_methods.pop(str(rpc_id), "") if rpc_id is not None else ""
                        if rpc_method:
                            frame, modified = _filter_dsh_response_payload(
                                rpc_method,
                                frame,
                                user_key,
                                user_id=user_id,
                                register_new=(rpc_method in ("session/create", "session/fork")),
                            )
                            if modified:
                                msg = json.dumps(frame, ensure_ascii=False)
                        else:
                            msg_sids = user_isolation.extract_session_ids(frame)
                            blocked = False
                            for sid in msg_sids:
                                owner = user_isolation.get_session_owner(sid)
                                if owner is not None and owner != user_key:
                                    blocked = True
                                    break
                            if blocked:
                                continue
                    await websocket.send_text(msg)
                else:
                    await websocket.send_bytes(msg)
        except (WebSocketDisconnect, websockets.ConnectionClosed):
            return

    tasks = {asyncio.create_task(client_to_up()), asyncio.create_task(up_to_client())}
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
    await asyncio.gather(*done, *pending, return_exceptions=True)
    try:
        await upstream.close()
    except Exception:
        pass


# Production SPA shim
_PROXY_API_SHIM = """<script>
(function () {
  var getAteToken = function () {
    try { return window.localStorage.getItem('access_token') || ''; } catch (e) { return ''; }
  };
  var rewriteApiPath = function (raw) {
    if (typeof raw !== 'string') return raw;
    if (raw === '/api') return '/chipagent-api';
    if (raw.indexOf('/api/') === 0) return '/chipagent-api/' + raw.slice(5);
    try {
      var u = new URL(raw, window.location.origin);
      if (u.origin === window.location.origin && (u.pathname === '/api' || u.pathname.indexOf('/api/') === 0)) {
        u.pathname = '/chipagent-api' + u.pathname.slice(4);
        return u.toString();
      }
    } catch (e) {}
    return raw;
  };
  var needsAteAuth = function (raw) {
    try {
      var u = new URL(raw, window.location.origin);
      return u.origin === window.location.origin && (
        u.pathname === '/chipagent-api' ||
        u.pathname.indexOf('/chipagent-api/') === 0 ||
        u.pathname.indexOf('/dsh/') === 0
      );
    } catch (e) {
      return false;
    }
  };
  var withAuthHeaders = function (rawUrl, existingHeaders) {
    var headers = new Headers(existingHeaders || {});
    if (needsAteAuth(rawUrl) && !headers.has('Authorization')) {
      var tok = getAteToken();
      if (tok) headers.set('Authorization', 'Bearer ' + tok);
    }
    return headers;
  };
  var activeTurn = { running: false, sessionId: '', startedAt: 0, promptRpcId: null };
  var notifyTurnState = function (state, sid) {
    try {
      if (window.parent && window.parent !== window) {
        window.parent.postMessage({ type: 'chipagent-turn-state', state: state, sessionId: sid || '' }, '*');
      }
    } catch (e) {}
  };
  var extractSessionId = function (obj) {
    if (!obj || typeof obj !== 'object') return '';
    return String(
      obj.sessionId ||
      (obj.request && obj.request.sessionId) ||
      (obj.params && obj.params.sessionId) ||
      (obj.params && obj.params.request && obj.params.request.sessionId) ||
      (obj.value && obj.value.sessionId) ||
      (obj.data && obj.data.sessionId) ||
      ''
    );
  };
  var extractDshEvent = function (frame) {
    if (!frame || typeof frame !== 'object') return null;
    if (frame.value && frame.value.event && typeof frame.value.event === 'object') return frame.value.event;
    if (frame.event && typeof frame.event === 'object') return frame.event;
    if (frame.data && frame.data.event && typeof frame.data.event === 'object') return frame.data.event;
    if (frame.params && frame.params.event && typeof frame.params.event === 'object') return frame.params.event;
    return null;
  };
  var markTurnStart = function (sid, rpcId) {
    activeTurn.running = true;
    activeTurn.sessionId = sid || '';
    activeTurn.startedAt = Date.now();
    activeTurn.promptRpcId = rpcId !== undefined ? rpcId : null;
    notifyTurnState('start', activeTurn.sessionId);
  };
  var markTurnEnd = function (sid) {
    if (!activeTurn.running) return;
    if (sid && activeTurn.sessionId && sid !== activeTurn.sessionId) return;
    var endedSid = activeTurn.sessionId;
    activeTurn.running = false;
    activeTurn.promptRpcId = null;
    notifyTurnState('end', endedSid);
  };
  var inspectDshFetch = function (urlStr, init, promise) {
    try {
      var u = new URL(urlStr, window.location.origin);
      if (u.pathname.indexOf('/dsh/api/') !== 0) return promise;
      var bodyObj = null;
      if (init && typeof init.body === 'string') {
        try { bodyObj = JSON.parse(init.body); } catch (e) {}
      }
      var sid = extractSessionId(bodyObj);
      if (u.pathname.indexOf('/dsh/api/session/prompt') === 0) {
        markTurnStart(sid, null);
        return promise.then(function (resp) {
          if (!resp || !resp.ok) markTurnEnd(sid);
          return resp;
        }, function (err) {
          markTurnEnd(sid);
          throw err;
        });
      }
      if (u.pathname.indexOf('/dsh/api/session/cancel') === 0) {
        markTurnEnd(sid);
      } else if (u.pathname.indexOf('/dsh/api/session/create') === 0 && !activeTurn.running) {
        notifyTurnState('reset', '');
      }
    } catch (e) {}
    return promise;
  };
  var origFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    if (typeof input === 'string') {
      var targetUrl = rewriteApiPath(input);
      var nextInit = Object.assign({}, init || {});
      nextInit.headers = withAuthHeaders(targetUrl, nextInit.headers);
      return inspectDshFetch(targetUrl, nextInit, origFetch(targetUrl, nextInit));
    }
    if (typeof Request !== 'undefined' && input instanceof Request) {
      var nextUrl = rewriteApiPath(input.url);
      var mergedHeaders = withAuthHeaders(nextUrl, (init && init.headers) || input.headers);
      var req = new Request(nextUrl, Object.assign({}, init || {}, { headers: mergedHeaders }));
      if (nextUrl === input.url && init === undefined) {
        return inspectDshFetch(nextUrl, init, origFetch(new Request(input, { headers: mergedHeaders })));
      }
      return inspectDshFetch(nextUrl, init, origFetch(req));
    }
    return origFetch(input, init);
  };
  if (typeof window.WebSocket === 'function') {
    var OrigWebSocket = window.WebSocket;
    var WrappedWebSocket = function (url, protocols) {
      var ws = protocols !== undefined ? new OrigWebSocket(url, protocols) : new OrigWebSocket(url);
      try {
        var urlStr = typeof url === 'string' ? url : String(url || '');
        if (urlStr.indexOf('/dsh/api/') !== -1) {
          var origWsSend = ws.send.bind(ws);
          ws.send = function (data) {
            if (typeof data === 'string') {
              try {
                var outFrame = JSON.parse(data);
                var method = String(outFrame && outFrame.method || '').replace(/^\/+/, '');
                if (method === 'session/prompt') {
                  markTurnStart(extractSessionId(outFrame), outFrame.rpcId);
                } else if (method === 'session/cancel') {
                  markTurnEnd(extractSessionId(outFrame));
                } else if (method === 'session/create' && !activeTurn.running) {
                  notifyTurnState('reset', '');
                }
              } catch (e) {}
            }
            return origWsSend(data);
          };
          ws.addEventListener('message', function (ev) {
            if (!ev || typeof ev.data !== 'string') return;
            try {
              var inFrame = JSON.parse(ev.data);
              if (!inFrame || typeof inFrame !== 'object') return;
              if (inFrame.type === 'rpc-response' && activeTurn.promptRpcId !== null && inFrame.rpcId === activeTurn.promptRpcId) {
                if (inFrame.result && inFrame.result.ok === false) {
                  markTurnEnd(activeTurn.sessionId);
                }
                return;
              }
              var evt = extractDshEvent(inFrame);
              if (!evt || !evt.type) return;
              var evtSid = extractSessionId(inFrame) || extractSessionId(evt);
              var evtTime = Number(evt.time || 0);
              if (evt.type === 'turn/end') {
                if (!evtTime || evtTime >= activeTurn.startedAt - 5000) {
                  markTurnEnd(evtSid);
                }
              } else if (evt.type === 'turn/start' && !activeTurn.running) {
                if (evtTime && evtTime >= Date.now() - 10000) {
                  markTurnStart(evtSid, null);
                }
              }
            } catch (e) {}
          });
        }
      } catch (e) {}
      return ws;
    };
    WrappedWebSocket.prototype = OrigWebSocket.prototype;
    WrappedWebSocket.CONNECTING = OrigWebSocket.CONNECTING;
    WrappedWebSocket.OPEN = OrigWebSocket.OPEN;
    WrappedWebSocket.CLOSING = OrigWebSocket.CLOSING;
    WrappedWebSocket.CLOSED = OrigWebSocket.CLOSED;
    window.WebSocket = WrappedWebSocket;
  }
  var origXhrOpen = XMLHttpRequest.prototype.open;
  var origXhrSetHeader = XMLHttpRequest.prototype.setRequestHeader;
  var origXhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url) {
    var args = Array.prototype.slice.call(arguments);
    if (typeof url === 'string') {
      args[1] = rewriteApiPath(url);
      this._chipagentNeedsAuth = needsAteAuth(args[1]);
    } else {
      this._chipagentNeedsAuth = false;
    }
    this._chipagentHasAuth = false;
    return origXhrOpen.apply(this, args);
  };
  XMLHttpRequest.prototype.setRequestHeader = function (name, value) {
    if (typeof name === 'string' && name.toLowerCase() === 'authorization') {
      this._chipagentHasAuth = true;
    }
    return origXhrSetHeader.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function () {
    if (this._chipagentNeedsAuth && !this._chipagentHasAuth) {
      var tok = getAteToken();
      if (tok) origXhrSetHeader.call(this, 'Authorization', 'Bearer ' + tok);
    }
    return origXhrSend.apply(this, arguments);
  };
})();
</script>
"""


def _serve_frontend_index(request: Request, empty_message: str):
    """Serve frontend index.html and inject /chipagent-api rewrite shim when proxied via ATE frontend."""
    index_path = os.path.join(FRONTEND_DIST, "index.html")
    if not os.path.exists(index_path):
        return JSONResponse({"message": empty_message}, status_code=200)
    with open(index_path, "r", encoding="utf-8") as handle:
        html = handle.read()
    if request.headers.get("x-chipagent-proxy") == "1":
        if "</head>" in html:
            html = html.replace("</head>", _PROXY_API_SHIM + "</head>", 1)
        else:
            html = _PROXY_API_SHIM + html
    return HTMLResponse(
        content=html,
        headers={"Cache-Control": "no-store", "Vary": "X-ChipAgent-Proxy"},
    )


@app.get("/")
async def serve_index(request: Request):
    return _serve_frontend_index(request, "ChipAgent API - frontend not built")


@app.get("/{full_path:path}")
async def serve_spa(full_path: str, request: Request):
    if full_path.startswith("api/") or full_path.startswith("dsh/"):
        return JSONResponse({"error": "Not found"}, status_code=404)
    file_path = os.path.join(FRONTEND_DIST, full_path)
    if os.path.isfile(file_path):
        return FileResponse(file_path, headers={"Cache-Control": "no-cache, must-revalidate"})
    return _serve_frontend_index(request, "ChipAgent API")


if __name__ == "__main__":
    import uvicorn
    import sys, io
    # 修复 Windows 控制台 GBK 编码问题（PyInstaller 打包后）
    if sys.stdout and hasattr(sys.stdout, 'buffer'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
    port = BACKEND_PORT
    print(f"[START] 芯片 Agent 后端启动: http://localhost:{port}")
    print(f"[START] API 文档: http://localhost:{port}/docs")
    uvicorn.run(app, host=BACKEND_HOST, port=port, log_level="info")

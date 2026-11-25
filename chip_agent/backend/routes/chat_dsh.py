# -*- coding: utf-8 -*-
"""dsh 桥接路由 —— 把 DeepSeek Harness 引擎接入ChipAgent前端"""
import os
import sys
import json
import time
import logging
import threading
import subprocess
import queue as thread_queue
import tempfile
import re

from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional
from fastapi.responses import StreamingResponse

logger = logging.getLogger("chat_dsh")

router = APIRouter(prefix="/api")

# ── 配置 ──────────────────────────────────────────────────────
from runtime_config import HOME_DIR, INSTALL_ROOT, SESSION_DIR, WORKSPACE_DIR

DSH_REPO = os.environ.get("DSH_REPO", str(INSTALL_ROOT / "dsh"))
DSH_CONFIG = os.environ.get("DSH_CONFIG", str(HOME_DIR / "profiles" / "web" / "cordis.patch.yml"))
DSH_SESSION_ROOT = os.environ.get("DSH_SESSION_ROOT", str(SESSION_DIR))
DSH_WORKSPACE = os.environ.get("DSH_WORKSPACE", str(WORKSPACE_DIR))
HALO_KEY_FILE = os.environ.get("HALO_KEY_FILE", str(HOME_DIR / "halo_key.tmp"))
DSH_RESTART_MARKER = INSTALL_ROOT / "data" / "dsh-restart.request"
NODE_EXE = os.environ.get("CHIP_NODE", str(INSTALL_ROOT / "tools" / "node" / "node.exe"))

_proc: Optional[subprocess.Popen] = None
_proc_lock = threading.Lock()
_current_model: str = "glm-5.2"
_pending: dict = {}
_next_id = [1]
_listeners: list = []
_listener_lock = threading.Lock()
# initialize 握手是否已完成：避免"复用在跑实例"的请求抢在 initialize 之前发出
_init_done = threading.Event()
# dsh 引擎的 stderr 落盘位置（原来被 DEVNULL 丢弃，导致崩溃只剩一个退出码）
_DSH_LOG_FILE = str(HOME_DIR / "logs" / "dsh-engine.log")


def _atomic_write_text(target: str, content: str) -> None:
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".chipagent-", suffix=".tmp", dir=os.path.dirname(target))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _update_dsh_settings_file(
    compress_threshold: float = None,
    system_prompt: str = "",
    model: str = "",
    provider: str = "",
) -> None:
    """Update selected scalar settings while preserving DSH's YAML dialect elsewhere."""
    settings_file = os.path.join(HOME_DIR, "settings.yaml")
    try:
        with open(settings_file, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError:
        lines = []

    def update_namespace(namespace: str, updates: dict[str, str]) -> None:
        if not updates:
            return
        start = next((index for index, line in enumerate(lines) if line.rstrip("\r\n") == f"{namespace}:"), None)
        if start is None:
            if lines and not lines[-1].endswith(("\n", "\r")):
                lines[-1] += "\n"
            lines.append(f"{namespace}:\n")
            start = len(lines) - 1
            end = len(lines)
        else:
            end = len(lines)
            for index in range(start + 1, len(lines)):
                stripped = lines[index].strip()
                if stripped and not lines[index][0].isspace() and not stripped.startswith("#"):
                    end = index
                    break
        for key, value in updates.items():
            matcher = re.compile(rf"^(\s+)({re.escape(key)})\s*:")
            for index in range(start + 1, end):
                match = matcher.match(lines[index])
                if match:
                    lines[index] = f"{match.group(1)}{key}: {value}\n"
                    break
            else:
                lines.insert(end, f"  {key}: {value}\n")
                end += 1

    chipagent_updates = {}
    if compress_threshold is not None:
        chipagent_updates["compress_threshold"] = str(compress_threshold)
    if system_prompt:
        chipagent_updates["system_prompt"] = json.dumps(system_prompt, ensure_ascii=False)
    update_namespace("chipagent-config", chipagent_updates)
    default_model_updates = {}
    if provider:
        default_model_updates["provider"] = provider
    if model:
        default_model_updates["model"] = json.dumps(model, ensure_ascii=False)
    update_namespace("agent-default-model", default_model_updates)
    _atomic_write_text(settings_file, "".join(lines))


def _read_halo_key() -> str:
    try:
        with open(HALO_KEY_FILE, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _stderr_loop(proc: subprocess.Popen):
    """把 dsh 子进程的 stderr 落盘。

    原实现用 stderr=subprocess.DEVNULL 丢弃引擎的全部报错——启动失败、模块缺失、
    TS 编译错误、未捕获异常都只剩下一个退出码，这正是"502 难排查"的根因。
    改为追加写入 home/logs/dsh-engine.log，便于事后定位。
    """
    try:
        os.makedirs(os.path.dirname(_DSH_LOG_FILE), exist_ok=True)
        with open(_DSH_LOG_FILE, "a", encoding="utf-8", errors="replace") as f:
            f.write("\n===== dsh start %s pid=%s =====\n"
                    % (time.strftime("%Y-%m-%d %H:%M:%S"), proc.pid))
            f.flush()
            for raw in proc.stderr:
                line = raw.decode("utf-8", errors="replace")
                f.write(line if line.endswith("\n") else line + "\n")
                f.flush()
    except Exception as e:
        logger.warning("dsh stderr loop ended: %s", e)


def _reader_loop(proc: subprocess.Popen):
    global _proc
    try:
        for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                frame = json.loads(line)
            except Exception:
                continue
            rid = frame.get("id")
            if rid is not None and ("result" in frame or "error" in frame):
                ev_meta = _pending.pop(rid, None)
                if ev_meta is not None:
                    ev, result_box = ev_meta
                    result_box["result"] = frame.get("result")
                    result_box["error"] = frame.get("error")
                    ev.set()
                continue
            method = frame.get("method", "")
            with _listener_lock:
                listeners = list(_listeners)
            for q in listeners:
                try:
                    q.put_nowait({"method": method, "params": frame.get("params")})
                except Exception:
                    pass
    except Exception as e:
        logger.warning("dsh reader loop ended: %s", e)
    finally:
        with _proc_lock:
            if _proc is proc:
                _proc = None
        # 进程已结束：唤醒正在等 initialize 的调用方，避免白等 70s
        _init_done.set()


def _ensure_runtime(model: str = "glm-5.2", reasoning_effort: str = None) -> subprocess.Popen:
    """返回可用的 dsh 运行时。

    注意：**进程创建在 _proc_lock 内，initialize 握手在锁外**。
    原实现把 30s 就绪等待 + initialize(timeout=60) 全放在锁内，导致单次最长持锁
    约 90s，期间所有对话请求串行阻塞（表现为"发消息没反应、过一会儿一起冒出来"）。
    """
    global _proc, _current_model
    with _proc_lock:
        if _proc is not None and _proc.poll() is None and model != _current_model:
            try:
                _proc.kill()
                _proc.wait(timeout=5)
            except Exception:
                pass
            _proc = None
        if _proc is not None and _proc.poll() is None:
            proc = _proc
            need_init = False
        else:
            # 从ChipAgent config 读系统提示词，注入 dsh 环境变量
            _sys_prompt = ""
            try:
                sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "services"))
                from services.config_service import get_config as _gc
                _cfg = _gc()
                _sys_prompt = _cfg.get("system_prompt", "") or ""
            except Exception:
                pass
            env = {**os.environ,
                   "HALO_API_KEY": _read_halo_key(),
                   "DSH_SESSION_ROOT": DSH_SESSION_ROOT,
                   "DSH_REASONING_FILE": os.path.join(os.path.dirname(DSH_CONFIG), "reasoning_effort.tmp")}
            # 压缩阈值：cordis.patch.yml 里 thresholdRatio 读此环境变量，缺省回退 1.0（等于几乎不压缩）
            try:
                _cfg_file = os.path.join(os.path.dirname(DSH_CONFIG), "chipagent-config.json")
                with open(_cfg_file, "r", encoding="utf-8") as _f:
                    _th = json.load(_f).get("compress_threshold")
                if _th is not None:
                    env["DSH_COMPRESS_THRESHOLD"] = str(_th)
            except Exception:
                pass
            if _sys_prompt:
                env["DSH_SYSTEM_PROMPT"] = _sys_prompt
            proc = subprocess.Popen(
                [NODE_EXE, "--import", "tsx/esm",
                 os.path.join(DSH_REPO, "packages/examples/jsonrpc-demo/src/bin.ts"),
                 DSH_CONFIG],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,   # 不再 DEVNULL：stderr 由 _stderr_loop 落盘
                cwd=DSH_REPO, env=env)
            threading.Thread(target=_reader_loop, args=(proc,), daemon=True).start()
            threading.Thread(target=_stderr_loop, args=(proc,), daemon=True).start()
            _proc = proc
            _current_model = model
            _init_done.clear()
            need_init = True

    if not need_init:
        # 复用在跑的实例。若它正在初始化，等它完成，避免请求抢在 initialize 之前发出
        _init_done.wait(timeout=70)
        return _proc or proc

    # ── 以下在 _proc_lock 之外：就绪检查 + initialize 握手可能耗时数十秒 ──
    try:
        # 原写法 `len(_pending) >= 0` 恒为真，是个假的等待条件（等于没判断），已移除。
        # 真正的就绪由下面的 initialize 握手确认；这里只快速确认进程没当场退出。
        if proc.poll() is not None:
            raise RuntimeError(
                f"dsh 启动即退出 code={proc.returncode}（引擎日志: {_DSH_LOG_FILE}）")
        _request(proc, "initialize", {
            "cwd": DSH_WORKSPACE, "provider": "halo", "model": model,
        }, timeout=60)
        logger.info("dsh runtime pid=%s model=%s", proc.pid, model)
    finally:
        _init_done.set()
    return proc


def _request(proc: subprocess.Popen, method: str, params: dict, timeout: float = 120):
    _next_id[0] += 1
    rid = _next_id[0]
    ev = threading.Event()
    box: dict = {}
    _pending[rid] = (ev, box)
    frame = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}
    try:
        proc.stdin.write((json.dumps(frame) + "\n").encode("utf-8"))
        proc.stdin.flush()
    except Exception as e:
        _pending.pop(rid, None)
        raise RuntimeError(f"dsh runtime 写入失败: {e}")
    if not ev.wait(timeout):
        _pending.pop(rid, None)
        raise RuntimeError(f"dsh runtime 响应超时: {method}")
    if box.get("error"):
        raise RuntimeError(f"dsh 协议错误: {box['error']}")
    return box.get("result")


def _sse(event_type: str, data: dict) -> str:
    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class ChatDshRequest(BaseModel):
    messages: list[dict] = []
    user_msg: str = ""
    project: Optional[str] = None
    model: Optional[str] = None
    reasoning_effort: Optional[str] = None


@router.post("/chat_dsh")
async def chat_dsh(req: ChatDshRequest):
    async def event_stream():
        loop_q: thread_queue.Queue = thread_queue.Queue()
        with _listener_lock:
            _listeners.append(loop_q)
        session_id = f"chipagent-{req.project or 'default'}"
        finished = {"ok": False}
        try:
            model = req.model or "glm-5.2"
            reasoning_effort = req.reasoning_effort or ""
            proc = _ensure_runtime(model)
            # 每条消息前写推理等级到临时文件，插件每次 hook agent/request 时读最新值
            _effort_file = os.path.join(os.path.dirname(DSH_CONFIG), "reasoning_effort.tmp")
            try:
                with open(_effort_file, "w", encoding="utf-8") as f:
                    f.write(reasoning_effort or "off")
            except Exception:
                pass
            _request(proc, "session/prompt", {
                "sessionId": session_id,
                "contentBlocks": [{"type": "text", "text": req.user_msg}],
            }, timeout=30)
            deadline = time.time() + 600
            while time.time() < deadline:
                try:
                    evt = loop_q.get(timeout=1.0)
                except thread_queue.Empty:
                    yield _sse("heartbeat", {})
                    continue
                if evt["method"] != "session.event":
                    if evt["method"] == "session.status" \
                            and evt["params"].get("status") == "idle":
                        break
                    continue
                p = evt["params"] or {}
                if p.get("sessionId") != session_id:
                    continue
                event = p.get("event") or {}
                etype = event.get("type")
                data = event.get("data") or {}
                if etype == "assistant/chunk":
                    chunk = data.get("chunk") or {}
                    ct = chunk.get("type")
                    if ct == "text-delta":
                        yield _sse("stream", {"chunk": chunk.get("text", "")})
                    elif ct == "reasoning-delta":
                        yield _sse("reasoning", {"chunk": chunk.get("text", "")})
                elif etype == "tool/call":
                    args_raw = data.get("arguments", "")
                    try:
                        args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
                    except Exception:
                        args = args_raw
                    yield _sse("tool_start", {"name": data.get("name", ""), "args": args})
                elif etype == "tool/result":
                    yield _sse("tool", {
                        "name": data.get("name", ""),
                        "args": "",
                        "result": data.get("result"),
                        "success": data.get("success", True),
                    })
                elif etype == "assistant/message":
                    text = data.get("text", "")
                    if text:
                        yield _sse("stream", {"chunk": text})
                elif etype == "turn/end":
                    finished["ok"] = True
                    yield _sse("done", {"reply": data.get("reply", "")})
                    break
        except Exception as e:
            yield _sse("error", {"msg": f"dsh 桥接错误: {e}"})
        finally:
            with _listener_lock:
                try:
                    _listeners.remove(loop_q)
                except ValueError:
                    pass
    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/chat_dsh/model")
async def chat_dsh_model():
    return {"model": _current_model}


@router.post("/chat_dsh/model")
async def set_chat_dsh_model(body: dict):
    global _current_model, _proc
    model = body.get("model", "glm-5.2")
    _current_model = model
    with _proc_lock:
        if _proc is not None and _proc.poll() is None:
            try:
                _proc.kill()
                _proc.wait(timeout=5)
            except Exception:
                pass
            _proc = None
    return {"model": _current_model}


def _infer_model_vision(model_id: str, explicit_val=None) -> bool:
    """Resolve whether a model accepts native image input."""
    if isinstance(explicit_val, bool):
        return explicit_val
    low = (model_id or "").strip().lower()
    if not low:
        return False
    if any(tok in low for tok in ("-vl", "vision", "pixtral", "llava", "glm-4v", "glm-ocr")):
        return True
    if any(tok in low for tok in ("gemini", "claude-3", "claude-4", "claude-opus", "claude-sonnet", "claude-haiku", "gpt-4o", "gpt-4.1", "gpt-5", "qwen36", "qwen38")):
        return True
    return False


def _normalize_model_entries(models: list, default_model: str = "") -> list[dict]:
    """Normalize model list entries (dict or str) and deduplicate by model id."""
    normalized: list[dict] = []
    seen: set[str] = set()
    items = list(models or [])
    if not items and default_model:
        items.append(default_model)
    for item in items:
        if isinstance(item, dict):
            model_id = str(item.get("id") or "").strip()
            if not model_id or model_id in seen:
                continue
            seen.add(model_id)
            cw = item.get("contextWindow")
            mt = item.get("maxTokens")
            reasoning = item.get("reasoning", True)
            normalized.append({
                "id": model_id,
                "contextWindow": int(cw) if isinstance(cw, (int, float)) and int(cw) > 0 else 128000,
                "maxTokens": int(mt) if isinstance(mt, (int, float)) and int(mt) > 0 else 16000,
                "reasoning": bool(reasoning),
                "vision": _infer_model_vision(model_id, item.get("vision")),
            })
        else:
            model_id = str(item or "").strip()
            if not model_id or model_id in seen:
                continue
            seen.add(model_id)
            normalized.append({
                "id": model_id,
                "contextWindow": 205000 if model_id == "glm-5.2" else 128000,
                "maxTokens": 32000 if model_id == "glm-5.2" else 16000,
                "reasoning": True,
                "vision": _infer_model_vision(model_id),
            })
    return normalized


def _sync_models_to_cordis(models: list, default_model: str = "", provider_name: str = "") -> int:
    """Synchronize the model list and optional displayName into llm-pi-ai providers.halo in cordis.patch.yml."""
    entries = _normalize_model_entries(models, default_model=default_model)
    if not entries:
        return 0

    with open(DSH_CONFIG, "r", encoding="utf-8") as f:
        lines = f.readlines()

    out: list[str] = []
    in_models = False
    replaced = False
    clean_pname = (provider_name or "").strip()
    for line in lines:
        stripped = line.strip()
        if clean_pname and stripped.startswith("displayName:") and not replaced:
            indent = line[: len(line) - len(line.lstrip())]
            out.append(f"{indent}displayName: {json.dumps(clean_pname, ensure_ascii=False)}\n")
            continue
        if stripped == "models:":
            in_models = True
            out.append(line)
            indent = line[: len(line) - len(line.lstrip())] + "  "
            for entry in entries:
                out.append(f"{indent}- id: {entry['id']}\n")
                if entry.get("contextWindow"):
                    out.append(f"{indent}  contextWindow: {entry['contextWindow']}\n")
                if entry.get("maxTokens"):
                    out.append(f"{indent}  maxTokens: {entry['maxTokens']}\n")
                input_str = "[text, image]" if entry.get("vision") else "[text]"
                out.append(f"{indent}  input: {input_str}\n")
                if entry.get("reasoning", True):
                    out.append(f"{indent}  reasoningEfforts:\n")
                    out.append(f"{indent}    off: null\n")
                    out.append(f"{indent}    minimal: minimal\n")
                    out.append(f"{indent}    low: low\n")
                    out.append(f"{indent}    medium: medium\n")
                    out.append(f"{indent}    high: high\n")
                    out.append(f"{indent}    xhigh: xhigh\n")
                    out.append(f"{indent}    max: max\n")
            replaced = True
            continue
        if in_models:
            if stripped and not stripped.startswith("-") and not stripped.startswith("#"):
                indent_of_models = None
                for l in out:
                    if l.strip() == "models:":
                        indent_of_models = len(l) - len(l.lstrip())
                        break
                cur_indent = len(line) - len(line.lstrip())
                if indent_of_models is not None and cur_indent <= indent_of_models:
                    in_models = False
                    out.append(line)
                    continue
            continue
        out.append(line)

    if not replaced:
        return 0
    _atomic_write_text(DSH_CONFIG, "".join(out))
    os.makedirs(DSH_RESTART_MARKER.parent, exist_ok=True)
    _atomic_write_text(str(DSH_RESTART_MARKER), str(time.time()))
    global _proc
    with _proc_lock:
        if _proc is not None and _proc.poll() is None:
            try:
                _proc.kill()
                _proc.wait(timeout=5)
            except Exception:
                pass
            _proc = None
    return len(entries)


@router.post("/chat_dsh/sync_models")
async def sync_chat_dsh_models(body: dict):
    """Persist updated model list into cordis.patch.yml and trigger DSH reload."""
    models = [m for m in body.get("models", []) if m]
    if not models:
        return {"ok": False, "error": "Model list is empty"}
    n = _sync_models_to_cordis(models)
    return {"ok": n > 0, "count": n}


def _sync_dsh_config(api_key: str = "", api_url: str = "", model: str = "",
                     system_prompt: str = "", compress_threshold: float = None,
                     models: list = None, provider_name: str = "") -> dict:
    """Synchronize key AI settings to the DSH engine configuration files."""
    changed = []

    if api_key:
        try:
            with open(HALO_KEY_FILE, "w", encoding="utf-8") as f:
                f.write(api_key.strip())
            changed.append("api_key")
        except Exception as e:
            logger.warning("Failed to write halo_key.tmp: %s", e)

    if api_url or compress_threshold is not None:
        try:
            with open(DSH_CONFIG, "r", encoding="utf-8") as f:
                lines = f.readlines()
            out = []
            for line in lines:
                stripped = line.strip()
                # baseURL replacement preserving env override and direct private-IP fallback
                if api_url and stripped.startswith("baseURL:"):
                    from services import config_service

                    indent = line[: len(line) - len(line.lstrip())]
                    reachable_url = config_service.resolve_reachable_api_url(api_url, api_key or "")
                    out.append(
                        f"{indent}baseURL: !!js process.env.CHIP_LLM_BASE_URL || {json.dumps(reachable_url.rstrip('/'))}\n"
                    )
                    changed.append("api_url")
                    continue
                if compress_threshold is not None and stripped.startswith("thresholdRatio:"):
                    indent = line[: len(line) - len(line.lstrip())]
                    out.append(f"{indent}thresholdRatio: !!js Number(process.env.DSH_COMPRESS_THRESHOLD || '1.0')\n")
                    changed.append("compress_threshold")
                    continue
                out.append(line)
            _atomic_write_text(DSH_CONFIG, "".join(out))
        except Exception as e:
            logger.warning("Failed to write cordis.patch.yml: %s", e)

    if models:
        try:
            synced_count = _sync_models_to_cordis(models, default_model=model, provider_name=provider_name)
            if synced_count > 0:
                changed.append("models")
        except Exception as e:
            logger.warning("Failed to sync models to cordis.patch.yml: %s", e)

    if system_prompt:
        changed.append("system_prompt")
    if model:
        changed.append("model")

    if compress_threshold is not None or system_prompt:
        plugin_config = os.path.join(HOME_DIR, "profiles", "web", "chipagent-config.json")
        try:
            try:
                with open(plugin_config, "r", encoding="utf-8") as handle:
                    plugin_value = json.load(handle)
            except (OSError, ValueError):
                plugin_value = {}
            if compress_threshold is not None:
                plugin_value["compress_threshold"] = compress_threshold
            if system_prompt:
                plugin_value["system_prompt"] = system_prompt
            _atomic_write_text(plugin_config, json.dumps(plugin_value, ensure_ascii=False, indent=2))
        except Exception:
            logger.exception("failed to write the DSH settings mirror")
            raise

        try:
            _update_dsh_settings_file(compress_threshold, system_prompt, model)
        except Exception:
            logger.exception("failed to write the authoritative DSH settings")
            raise
    elif model:
        _update_dsh_settings_file(model=model)

    if changed:
        os.makedirs(DSH_RESTART_MARKER.parent, exist_ok=True)
        _atomic_write_text(str(DSH_RESTART_MARKER), str(time.time()))
        global _proc
        with _proc_lock:
            if _proc is not None and _proc.poll() is None:
                try:
                    _proc.kill()
                    _proc.wait(timeout=5)
                except Exception:
                    pass
                _proc = None

    return {"changed": changed}


def _upsert_dsh_env_keys(env_updates: dict[str, str]) -> None:
    """Persist provider API keys into DSH_HOME/.env and current process environment."""
    if not env_updates:
        return
    env_file = os.path.join(HOME_DIR, ".env")
    try:
        with open(env_file, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        lines = []

    remaining = dict(env_updates)
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#"):
            k = stripped.split("=", 1)[0].strip()
            if k in remaining:
                val = remaining.pop(k)
                os.environ[k] = val
                out.append(f"{k}={val}\n")
                continue
        out.append(line)

    for k, val in remaining.items():
        os.environ[k] = val
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(f"{k}={val}\n")

    _atomic_write_text(env_file, "".join(out))


def _sync_providers_catalog_to_cordis(
    catalog: list[dict], default_route: str = "halo", default_model: str = ""
) -> dict:
    """Write all enabled public and per-user LLM provider routes into cordis.patch.yml and .env."""
    from services import config_service

    valid_routes: list[dict] = []
    env_updates: dict[str, str] = {}

    for item in catalog or []:
        if not isinstance(item, dict):
            continue
        route_key = re.sub(r"[^a-zA-Z0-9_-]", "_", str(item.get("route_key") or "").strip()).strip("_")
        if not route_key:
            continue
        models = _normalize_model_entries(item.get("models") or [])
        if not models:
            continue
        base_url = str(item.get("base_url") or "").strip()
        if not base_url:
            continue
        api_key = str(item.get("api_key") or "").strip()
        if route_key == "halo" and not api_key:
            api_key = _read_halo_key()

        reachable_url = config_service.resolve_reachable_api_url(base_url, api_key)
        env_key = "HALO_API_KEY" if route_key == "halo" else f"CHIP_LLM_KEY_{route_key.replace('-', '_').upper()}"
        if api_key:
            env_updates[env_key] = api_key

        valid_routes.append({
            "route_key": route_key,
            "display_name": str(item.get("display_name") or route_key).strip(),
            "base_url": reachable_url.rstrip("/"),
            "env_key": env_key if api_key else "",
            "models": models,
        })

    if not valid_routes:
        return {"ok": False, "error": "No valid provider routes with models", "count": 0}

    _upsert_dsh_env_keys(env_updates)

    resolved_default_route = default_route if any(r["route_key"] == default_route for r in valid_routes) else valid_routes[0]["route_key"]
    route_obj = next((r for r in valid_routes if r["route_key"] == resolved_default_route), valid_routes[0])
    resolved_default_model = default_model if any(m["id"] == default_model for m in route_obj["models"]) else route_obj["models"][0]["id"]

    yaml_lines: list[str] = [
        "# 1. llm-pi-ai: multi-provider routes (public + per-user isolated)\n",
        "- id: llm-pi-ai\n",
        "  config:\n",
        "    providers:\n",
    ]
    for r in valid_routes:
        yaml_lines.append(f"      {r['route_key']}:\n")
        yaml_lines.append(f"        displayName: {json.dumps(r['display_name'], ensure_ascii=False)}\n")
        yaml_lines.append("        api: openai-completions\n")
        yaml_lines.append(f"        baseURL: {json.dumps(r['base_url'], ensure_ascii=False)}\n")
        if r["env_key"]:
            yaml_lines.append(f"        apiKeyEnv: {r['env_key']}\n")
        yaml_lines.append("        compat:\n")
        yaml_lines.append("          supportsDeveloperRole: false\n")
        yaml_lines.append("        models:\n")
        for m in r["models"]:
            yaml_lines.append(f"          - id: {m['id']}\n")
            if m.get("contextWindow"):
                yaml_lines.append(f"            contextWindow: {m['contextWindow']}\n")
            if m.get("maxTokens"):
                yaml_lines.append(f"            maxTokens: {m['maxTokens']}\n")
            input_str = "[text, image]" if m.get("vision") else "[text]"
            yaml_lines.append(f"            input: {input_str}\n")
            if m.get("reasoning", True):
                yaml_lines.append("            reasoningEfforts:\n")
                for eff_k, eff_v in (
                    ("off", "null"),
                    ("minimal", "minimal"),
                    ("low", "low"),
                    ("medium", "medium"),
                    ("high", "high"),
                    ("xhigh", "xhigh"),
                    ("max", "max"),
                ):
                    yaml_lines.append(f"              {eff_k}: {eff_v}\n")
        max_cw = max((m.get("contextWindow") or 128000) for m in r["models"])
        yaml_lines.append(f"        defaultContextWindow: {max_cw}\n")
        yaml_lines.append("        streamIdleTimeoutMs: 120000\n")
    yaml_lines.append("\n")

    with open(DSH_CONFIG, "r", encoding="utf-8") as f:
        existing_lines = f.readlines()

    start_idx = next((i for i, l in enumerate(existing_lines) if l.strip().startswith("- id: llm-pi-ai") or l.strip().startswith("# 1. llm-pi-ai")), 0)
    end_idx = next((i for i, l in enumerate(existing_lines) if i > start_idx and (l.strip().startswith("- id: agent-default-model") or l.strip().startswith("# 2. agent-default-model"))), None)
    if end_idx is None:
        return {"ok": False, "error": "Invalid cordis.patch.yml structure", "count": 0}

    tail_lines = existing_lines[end_idx:]
    updated_tail: list[str] = []
    in_default_model = False
    for l in tail_lines:
        st = l.strip()
        if st.startswith("- id: agent-default-model"):
            in_default_model = True
            updated_tail.append(l)
            continue
        if in_default_model:
            if st.startswith("provider:"):
                indent = l[: len(l) - len(l.lstrip())]
                updated_tail.append(f"{indent}provider: {resolved_default_route}\n")
                continue
            if st.startswith("model:"):
                indent = l[: len(l) - len(l.lstrip())]
                updated_tail.append(f"{indent}model: {json.dumps(resolved_default_model)}\n")
                continue
            if st.startswith("- id:") or st.startswith("# 3."):
                in_default_model = False
        updated_tail.append(l)

    new_content = "".join(existing_lines[:start_idx] + yaml_lines + updated_tail)
    _atomic_write_text(DSH_CONFIG, new_content)
    _update_dsh_settings_file(model=resolved_default_model, provider=resolved_default_route)

    os.makedirs(DSH_RESTART_MARKER.parent, exist_ok=True)
    _atomic_write_text(str(DSH_RESTART_MARKER), str(time.time()))
    global _proc
    with _proc_lock:
        if _proc is not None and _proc.poll() is None:
            try:
                _proc.kill()
                _proc.wait(timeout=5)
            except Exception:
                pass
            _proc = None

    return {
        "ok": True,
        "count": len(valid_routes),
        "default_route": resolved_default_route,
        "default_model": resolved_default_model,
    }


@router.post("/chat_dsh/sync_config")
async def sync_dsh_config(body: dict):
    """Synchronize api_key/api_url/model/models/system_prompt/compress_threshold to DSH."""
    return _sync_dsh_config(
        api_key=body.get("api_key", ""),
        api_url=body.get("api_url", ""),
        model=body.get("model", ""),
        system_prompt=body.get("system_prompt", ""),
        compress_threshold=body.get("compress_threshold"),
        models=body.get("models"),
    )


@router.get("/chat_dsh/models")
async def chat_dsh_models():
    """从 cordis.yml 读当前白名单里的模型。"""
    try:
        with open(DSH_CONFIG, "r", encoding="utf-8") as f:
            content = f.read()
        import re
        ids = re.findall(r"-\s+id:\s*(\S+)", content.split("models:", 1)[1]) if "models:" in content else []
        # 只取 models 块内的（到 defaultContextWindow 为止）
        block = content.split("models:", 1)[1].split("defaultContextWindow")[0] if "models:" in content else ""
        ids = re.findall(r"-\s+id:\s*(\S+)", block)
        return {"models": [{"id": i, "displayName": i} for i in ids]}
    except Exception as e:
        return {"models": [], "error": str(e)}


@router.get("/chat_dsh/state")
async def chat_dsh_state(project: Optional[str] = None):
    session_id = f"chipagent-{project or 'default'}"
    return {"session_id": session_id, "running": False, "last_seq": 0, "log_exists": True}

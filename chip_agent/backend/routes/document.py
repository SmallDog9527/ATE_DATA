# -*- coding: utf-8 -*-
"""
document.py — POST /api/document/parse 文档解析端点。
POST /api/document/save-original 保存原始文件到项目 docs/

设计理念：
1. 已知格式（document_tools 里有解析器）→ 直接解析出文字
2. 未知格式 / 解析失败 → 不报错，保存文件到 sandbox/downloads/，
   返回 {ok:false, needs_agent:true, path:xxx} 让 agent 自己用 run_python 解析
   → agent 自进化：不知道怎么解析就自己 pip install + 写代码
"""
import os
import tempfile
import sys
import uuid

from fastapi import APIRouter, UploadFile, File, Form, Request
from fastapi.responses import JSONResponse, FileResponse
from urllib.parse import quote
from services import user_isolation

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

router = APIRouter(prefix="/api/document", tags=["document"])

# 已知格式（document_tools 里有对应解析器）
_KNOWN_EXTS = {'.pdf', '.docx', '.doc', '.wps', '.xlsx', '.xls', '.pptx', '.ppt',
               '.odt', '.ods', '.odp', '.rtf', '.html', '.htm', '.json', '.xml',
               '.txt', '.md', '.csv', '.log'}

# agent 自解析文件存放目录（sandbox 下的 downloads/）
_AGENT_PARSE_DIR = os.path.join(_PROJECT_ROOT, 'sandbox', 'downloads')

MAX_DOC_BYTES = 20 * 1024 * 1024  # 20MB
MAX_DOC_OUTPUT = 60000  # 输出截断


async def _read_limited(file: UploadFile, limit: int = MAX_DOC_BYTES) -> bytes:
    chunks = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            return b"".join(chunks)
        total += len(chunk)
        if total > limit:
            raise ValueError(f"file exceeds {limit // 1048576} MB")
        chunks.append(chunk)


@router.post("/parse")
async def parse_document(file: UploadFile = File(...)):
    """解析上传文档。

    返回三种结果：
    - {ok:true, text, name, format, images} — 已知格式，解析成功
    - {ok:false, needs_agent:true, path, name} — 未知格式/解析失败，文件已保存，让 agent 自己解析
    - {ok:false, text} — 真正的错误（文件过大等）
    """
    ext = os.path.splitext(file.filename or "")[1].lower()
    filename = os.path.basename(file.filename or "upload")

    tmp_path = None
    try:
        data = await _read_limited(file)
        if len(data) > MAX_DOC_BYTES:
            return JSONResponse(
                {"ok": False, "text": f"文件过大，最大支持 {MAX_DOC_BYTES // 1024 // 1024}MB"},
                status_code=400,
            )

        # 写临时文件
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name

        # ── 已知格式 → 尝试解析 ──
        if ext in _KNOWN_EXTS:
            from services.agent import document_tools
            md_text, images, err = document_tools.read_document_as_markdown(tmp_path, max_chars=MAX_DOC_OUTPUT)
            if not err:
                # 解析成功
                return JSONResponse({
                    "ok": True,
                    "text": md_text or "[文档内容为空]",
                    "name": filename,
                    "format": "markdown" if ext == '.docx' else "text",
                    "images": [{"name": img[0], "mime": img[2], "data": img[1]} for img in images] if images else [],
                })
            # 解析失败 → 降级到 agent 自解析
        # ── 未知格式 或 解析失败 → 保存文件让 agent 自己解析 ──
        os.makedirs(_AGENT_PARSE_DIR, exist_ok=True)
        dest = os.path.join(_AGENT_PARSE_DIR, f"{uuid.uuid4().hex[:10]}-{filename}")
        with open(dest, 'wb') as f:
            f.write(data)

        return JSONResponse({
            "ok": False,
            "needs_agent": True,
            "path": dest,
            "name": filename,
            "ext": ext,
            "hint": f"后端没有内置 {ext} 格式的解析器。文件已保存到 {dest}，请让 agent 用 run_python 自己解析。",
        })

    except ValueError as e:
        return JSONResponse({"ok": False, "text": str(e)}, status_code=413)
    except Exception as e:
        return JSONResponse({"ok": False, "text": f"解析错误: {e}"}, status_code=500)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


# ─── 按盘上路径解析文档（预览面板用，不走上传）─────────────────────────────
@router.get("/preview")
async def preview_document(path: str):
    """把盘上已有的文档解析成 markdown 文本，给预览面板用。

    浏览器不能内嵌渲染 .docx/.xlsx/.pptx，前端按扩展名分流到这里抽文字。
    """
    if not path or not os.path.isfile(path):
        return JSONResponse({"ok": False, "error": f"文件不存在: {path}"}, status_code=404)
    ext = os.path.splitext(path)[1].lower()
    if ext not in _KNOWN_EXTS:
        return JSONResponse({"ok": False, "error": f"不支持内嵌预览的格式: {ext or '(无扩展名)'}"}, status_code=415)
    try:
        from services.agent import document_tools
        md_text, _images, err = document_tools.read_document_as_markdown(path, max_chars=MAX_DOC_OUTPUT)
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"解析失败: {e}"}, status_code=500)
    if err:
        return JSONResponse({"ok": False, "error": str(err)}, status_code=500)
    return JSONResponse({"ok": True, "text": md_text or "[文档内容为空]"})


@router.get("/download")
async def download_document(request: Request, path: str):
    """Download a deliverable file generated by the AI agent from workspace or data directories."""
    user = user_isolation.resolve_user_from_connection(request)
    if not user:
        return JSONResponse({"ok": False, "error": "Authentication required"}, status_code=401)

    raw_path = (path or "").strip()
    if not raw_path:
        return JSONResponse({"ok": False, "error": "File path is required"}, status_code=400)

    resolved_path = raw_path
    if not os.path.isfile(resolved_path):
        rel = raw_path.lstrip("/\\")
        user_ws = str(user_isolation.get_user_workspace(user["user_key"]))
        candidates = [
            os.path.join(user_ws, rel),
            os.path.join("/app/workspace", rel),
            os.path.join("/app/data/Temp", rel),
            os.path.join("/app/data", rel),
            os.path.join(_PROJECT_ROOT, rel),
        ]
        for cand in candidates:
            if os.path.isfile(cand):
                resolved_path = cand
                break

    if not os.path.isfile(resolved_path):
        return JSONResponse({"ok": False, "error": f"File not found: {path}"}, status_code=404)

    real_target = os.path.realpath(resolved_path)
    allowed_roots = [
        os.path.realpath(_PROJECT_ROOT),
        os.path.realpath("/app/data"),
        os.path.realpath("/app/workspace"),
    ]
    if not any(real_target == root or real_target.startswith(root + os.sep) for root in allowed_roots):
        return JSONResponse({"ok": False, "error": "Access denied to path outside workspace"}, status_code=403)

    users_ws_root = os.path.realpath("/app/workspace/users")
    if real_target.startswith(users_ws_root + os.sep):
        own_ws = os.path.realpath(str(user_isolation.get_user_workspace(user["user_key"])))
        if (
            real_target != own_ws
            and not real_target.startswith(own_ws + os.sep)
            and user.get("role") != "admin"
        ):
            return JSONResponse({"ok": False, "error": "Forbidden: file belongs to another user"}, status_code=403)

    filename = os.path.basename(real_target)
    return FileResponse(
        real_target,
        media_type="application/octet-stream",
        filename=filename,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


# ─── 保存原始文件到项目 docs/ 目录 ─────────────────────────────────────────
@router.post("/save-original")
async def save_original_file(
    file: UploadFile = File(...),
    project: str = Form(""),
):
    """把上传的原始文件保存到指定项目的 docs/ 目录。
    请求体用 multipart: file=..., project=...
    返回 {ok, path} 或 {ok: False, error}
    """
    if not project:
        return JSONResponse({"ok": False, "error": "缺少 project 参数"}, status_code=400)

    # 安全校验
    if "/" in project or "\\" in project or project in (".", ".."):
        return JSONResponse({"ok": False, "error": "项目名非法"}, status_code=400)

    from services.agent.projects import _project_base
    docs_dir = os.path.join(_project_base(project), "docs")
    if not os.path.isdir(docs_dir):
        return JSONResponse({"ok": False, "error": f"项目不存在或无 docs 目录: {project}"}, status_code=404)

    filename = os.path.basename(file.filename or "upload")
    # 防止路径穿越
    filename = filename.replace("/", "_").replace("\\", "_")
    if not filename:
        return JSONResponse({"ok": False, "error": "文件名无效"}, status_code=400)

    dest = os.path.join(docs_dir, filename)
    try:
        data = await _read_limited(file)
        fd, temp_name = tempfile.mkstemp(prefix=".upload-", suffix=".tmp", dir=docs_dir)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, dest)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
        return JSONResponse({"ok": True, "path": filename, "size": len(data)})
    except ValueError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=413)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

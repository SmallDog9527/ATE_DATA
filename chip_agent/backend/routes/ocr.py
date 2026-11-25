# -*- coding: utf-8 -*-
"""
ocr.py — POST /api/ocr 图片识别端点。

聊天输入框传入图片时，前端把图片文件 POST 到这里做 OCR：
- 用 gui/image_tools.py 的 image_to_text()（视觉模型优先，失败降级本地 OCR）
- 复用 agent_service 的路径隔离（sys.path 插入 gui/ + chdir gui/），
  确保 import image_tools 和读取 gui/config.json 的 vision_api 配置都正常。

安全加固：
- 魔术字节校验（不只看扩展名，防止伪造）
- 文件大小限制（≤10MB）
- 输出文本截断（≤50000字符）
"""
import asyncio
import os
import tempfile
import sys

from fastapi import APIRouter, UploadFile, File
from fastapi.responses import JSONResponse

# 确保项目根在 sys.path 上
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# 延迟导入 image_tools（从新的包位置）
_ImageTools = None


def _ensure_imported():
    global _ImageTools
    if _ImageTools is None:
        try:
            from services.agent import image_tools
        except ImportError:
            from services.agent import image_tools
        _ImageTools = image_tools
    return _ImageTools


router = APIRouter(prefix="/api", tags=["ocr"])

# 允许的图片扩展名 + 对应魔术字节（文件头校验）
_IMAGE_MAGIC = {
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1"],
    ".jpeg": [b"\xff\xd8\xff", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1"],
    ".bmp": [b"BM"],
    ".gif": [b"GIF87a", b"GIF89a"],
    ".webp": [b"RIFF"],  # webp 以 RIFF 开头
}

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10MB
MAX_OCR_OUTPUT = 50000  # 输出截断


def _check_magic(data: bytes, ext: str) -> bool:
    """校验文件魔术字节是否与扩展名匹配"""
    magics = _IMAGE_MAGIC.get(ext.lower())
    if not magics:
        return False
    return any(data.startswith(m) for m in magics)


@router.post("/ocr")
async def ocr_image(file: UploadFile = File(...)):
    """识别上传图片中的文字。返回 { ok, text }。"""
    # 校验扩展名
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in _IMAGE_MAGIC:
        return JSONResponse({"ok": False, "text": f"不支持的图片类型: {ext or '未知'}"}, status_code=400)

    tmp_path = None
    try:
        # 读取文件内容（先读进内存校验大小和魔术字节）
        data = await file.read()
        if len(data) > MAX_IMAGE_BYTES:
            return JSONResponse({"ok": False, "text": f"图片过大，最大支持 {MAX_IMAGE_BYTES // 1024 // 1024}MB"}, status_code=400)
        if len(data) < 8:
            return JSONResponse({"ok": False, "text": "文件过小，不是有效图片"}, status_code=400)
        # 魔术字节校验（防伪造扩展名）
        if not _check_magic(data, ext):
            return JSONResponse({"ok": False, "text": "文件内容与扩展名不符，可能为伪造文件"}, status_code=400)

        # 写临时文件（image_tools 按路径读取）
        suffix = ext if ext else ".png"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name

        image_tools = _ensure_imported()
        text, ok = await asyncio.to_thread(image_tools.image_to_text, tmp_path)
        if ok and text:
            # 截断输出，防止撑爆上下文
            if len(text) > MAX_OCR_OUTPUT:
                text = text[:MAX_OCR_OUTPUT] + "\n[truncated]"
            return JSONResponse({"ok": True, "text": text})
        return JSONResponse({"ok": False, "text": "OCR failed: no vision model configured or no recognizable text found"})
    except Exception as e:
        return JSONResponse({"ok": False, "text": f"OCR error: {e}"}, status_code=500)
    finally:
        # 清理临时文件
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
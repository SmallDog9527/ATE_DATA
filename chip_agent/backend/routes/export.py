# -*- coding: utf-8 -*-
"""
export.py — 导出文件落盘与定位，为"下载进度条 + 完成后可打开"提供后端支撑。

- POST /api/export/save    : 前端把内容 POST 过来，落盘到导出目录，返回绝对路径
- POST /api/export/reveal  : 资源管理器打开导出目录 / 定位到具体文件
- 导出目录                 : D:/chip-agent/data/exports/

设计说明：纯前端 Blob 下载没有真进度、也拿不到保存路径（无法"打开文件"）；
统一走后端落盘后，任何页面都能：上传即进度、完成即路径、点开即文件。
浏览器（dev）与 Electron（打包）行为一致。
"""
import os
import re
import sys
import time
import subprocess

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse
from runtime_config import EXPORT_DIR as RUNTIME_EXPORT_DIR

router = APIRouter(prefix="/api", tags=["export"])

EXPORT_DIR = str(RUNTIME_EXPORT_DIR)
MAX_BYTES = 200 * 1024 * 1024  # 单次导出上限 200MB

_ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _safe_name(name: str) -> str:
    n = _ILLEGAL.sub('_', (name or '').strip()) or 'export.txt'
    return n[-80:]


@router.post("/export/save")
async def export_save(payload: dict = Body(...)):
    """{filename, content(text)} → 落盘 exports 目录，返回 {ok, path, name, bytes}"""
    content = payload.get('content')
    if not isinstance(content, str):
        return JSONResponse({'error': 'content 必须是文本'}, status_code=400)
    data = content.encode('utf-8')
    if len(data) > MAX_BYTES:
        return JSONResponse({'error': f'超过 {MAX_BYTES // 1048576}MB 上限'}, status_code=413)
    filename = _safe_name(str(payload.get('filename') or 'export.txt'))
    base, ext = os.path.splitext(filename)
    os.makedirs(EXPORT_DIR, exist_ok=True)
    path = os.path.join(EXPORT_DIR, f'{base}_{time.strftime("%Y%m%d_%H%M%S")}{ext}')
    try:
        with open(path, 'wb') as f:
            f.write(data)
    except Exception as e:
        return JSONResponse({'error': f'写入失败: {e}'}, status_code=500)
    return {'ok': True, 'path': path, 'name': os.path.basename(path), 'bytes': len(data)}


@router.post("/export/reveal")
async def export_reveal(payload: dict = Body(...)):
    """{path?} → 资源管理器定位该文件；无 path 或文件不存在则打开导出目录"""
    p = str(payload.get('path') or '').strip()
    target = p if p and os.path.exists(p) else EXPORT_DIR
    try:
        if sys.platform == 'win32':
            if os.path.isfile(target):
                subprocess.Popen(['explorer', '/select,', os.path.normpath(target)])
            else:
                os.makedirs(target, exist_ok=True)
                os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == 'darwin':
            args = ['open', '-R', target] if os.path.isfile(target) else ['open', target]
            subprocess.Popen(args)
        else:
            folder = os.path.dirname(target) if os.path.isfile(target) else target
            subprocess.Popen(['xdg-open', folder])
        return {'ok': True}
    except Exception as e:
        return JSONResponse({'error': str(e)}, status_code=500)

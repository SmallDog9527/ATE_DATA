# -*- coding: utf-8 -*-
"""
projects.py — 我的项目路由。

项目卡片列表、项目详情、文件树、文件内容读取、创建项目、项目记忆。
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import os
import sys
import subprocess

from services import project_service, user_isolation


async def _bind_ate_user(request: Request):
    """Authenticate the ATE user and bind active user_key for project isolation."""
    user = user_isolation.resolve_user_from_connection(request)
    if not user:
        raise HTTPException(status_code=401, detail="ATE authentication required")
    token = user_isolation.set_active_user_key(user["user_key"])
    try:
        yield user
    finally:
        user_isolation.reset_active_user_key(token)


router = APIRouter(prefix="/api", tags=["projects"], dependencies=[Depends(_bind_ate_user)])


@router.get("/projects")
async def list_projects():
    """项目卡片列表 [{name, chips, platform, description}]。"""
    try:
        return JSONResponse(project_service.list_project_cards())
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/projects/{name}")
async def get_project(
    name: str = Path(description="项目名"),
):
    """项目详情。"""
    try:
        detail = project_service.get_project_detail(name)
        if detail is None:
            return JSONResponse({"error": f"项目不存在: {name}"}, status_code=404)
        return JSONResponse(detail)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/projects/{name}/tree")
async def get_project_tree(
    name: str = Path(description="项目名"),
):
    """项目文件树 [{name, type, children}]。"""
    try:
        tree = project_service.walk_project_tree(name)
        return JSONResponse({"name": name, "tree": tree})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


class CreateFileBody(BaseModel):
    path: str
    content: str = ''


@router.post("/projects/{name}/file")
async def create_project_file_route(
    name: str = Path(description="项目名"),
    body: CreateFileBody = ...,
):
    """在项目目录下创建新文件。"""
    try:
        result = project_service.create_project_file(name, body.path, body.content)
        if not result.get('ok'):
            return JSONResponse({"error": result.get('error', '创建失败')}, status_code=400)
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/projects/{name}/file")
async def read_project_file(
    name: str = Path(description="项目名"),
    path: str = Query(description="项目内相对路径"),
):
    """安全读取项目文件内容。二进制文件返回 binary=True + abs_path。"""
    try:
        result = project_service.read_project_file(name, path)
        if not result.get('ok'):
            return JSONResponse({"error": result.get('error', '文件不存在或路径非法')}, status_code=404)
        return JSONResponse({"path": path, **result})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


class OpenExternalBody(BaseModel):
    abs_path: str


@router.post("/projects/open-external")
async def open_external(body: OpenExternalBody):
    """用系统默认程序打开文件（如 .docx 用 Word 打开）。"""
    p = body.abs_path.strip()
    if not p or not os.path.isfile(p):
        return JSONResponse({"error": "文件不存在"}, status_code=404)
    try:
        if sys.platform == 'win32':
            os.startfile(p)  # type: ignore[attr-defined]
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', p])
        else:
            subprocess.Popen(['xdg-open', p])
        return JSONResponse({"ok": True})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.post("/projects/reveal")
async def reveal_in_folder(body: OpenExternalBody):
    """在资源管理器/访达中定位文件（所在目录打开并选中）。

    走 Python os/startfile+explorer 体系——dsh 引擎的 openWorkspacePath 用
    node execFile('explorer.exe') 在部分 Windows 机器上 spawn EPERM（企业
    安全软件拦 node 子进程），此端点与"打开文件"同源，实测可靠。
    文件不存在时退化为打开其所在目录。
    """
    p = body.abs_path.strip()
    if not p:
        return JSONResponse({"error": "缺少路径"}, status_code=400)
    try:
        if sys.platform == 'win32':
            if not os.path.exists(p):
                # 卡片/预览里的路径可能已过期（文件被移动或删除）：
                # 逐级上溯打开最近的真实存在祖先（目录直接打开，文件 select 其父目录）
                anc = os.path.dirname(os.path.normpath(p))
                while anc and not os.path.exists(anc):
                    nxt = os.path.dirname(anc)
                    if nxt == anc:
                        break
                    anc = nxt
                if not os.path.exists(anc):
                    return JSONResponse({"error": "文件与所在目录均已不存在"}, status_code=404)
                subprocess.Popen(['explorer', os.path.normpath(anc)])
                return JSONResponse({"ok": True, "note": "原文件已不存在，已打开所在目录"})
            subprocess.Popen(['explorer', '/select,', os.path.normpath(p)])
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', '-R', p])
        else:
            subprocess.Popen(['xdg-open', os.path.dirname(p) or '.'])
        return JSONResponse({"ok": True})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


class CreateProjectBody(BaseModel):
    name: str
    chips: str = ''
    platform: str = ''
    description: str = ''
    base_dir: str = ''   # 自定义存放路径（父目录）；空 = 默认路径


@router.post("/projects")
async def create_project(body: CreateProjectBody):
    """创建新项目（建目录结构 + project.yaml）。base_dir 非空时建在自定义路径下。"""
    try:
        result = project_service.create_project(
            body.name, chips=body.chips,
            description=body.description, platform=body.platform,
            base_dir=body.base_dir,
        )
        return JSONResponse({"ok": True, "project": result})
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/projects-default-dir")
async def projects_default_dir():
    """默认项目根目录（新建项目弹窗显示"默认路径"用）。"""
    try:
        return JSONResponse({"dir": project_service.get_default_projects_dir()})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/projects/{name}/memory")
async def get_project_memory(
    name: str = Path(description="项目名"),
):
    """项目记忆（frequent_chips / history / notes）。"""
    try:
        return JSONResponse(project_service.get_project_memory(name))
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)



class SaveConversationBody(BaseModel):
    messages: list  # [{role, content, ts?}]
    usage: dict | None = None  # {tokens, max_tokens} 可选


@router.get("/projects/{name}/conversation")
async def get_project_conversation(
    name: str = Path(description="项目名"),
):
    """读取项目对话历史。"""
    try:
        return JSONResponse(project_service.get_project_conversation(name))
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.post("/projects/{name}/conversation")
async def save_project_conversation(
    name: str = Path(description="项目名"),
    body: SaveConversationBody = ...,
):
    """保存项目对话历史。"""
    try:
        project_service.save_project_conversation(name, body.messages, body.usage)
        return JSONResponse({"ok": True})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)



@router.delete("/projects/{name}")
async def delete_project(
    name: str = Path(description="项目名"),
    remove_files: bool = Query(default=True, description="是否删除磁盘文件；False 仅移出项目列表"),
):
    """删除项目。自定义路径项目可 remove_files=False 保留磁盘文件夹。"""
    try:
        result = project_service.delete_project(name, remove_files=remove_files)
        if not result.get("ok"):
            return JSONResponse({"error": result.get("error", "删除失败")}, status_code=404)
        return JSONResponse({"ok": True})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

# -*- coding: utf-8 -*-
"""
project_service.py — 后端隔离层：把 gui/projects.py 的多项目工作区能力暴露给 FastAPI。

除封装 list_projects / get_project / get_project_memory / create_project 外，
新增 walk_project_tree（文件树遍历）和 read_project_file（安全文件读取）。
路径安全：read_project_file 用 realpath 校验文件必须在项目目录内，防穿越。
"""
import os
import sys

# ── 项目路径（兼容 PyInstaller 冻结环境）──────────────────────────────
if getattr(sys, 'frozen', False):
    _PROJECT_ROOT = sys._MEIPASS
else:
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)
_GUI_DIR = os.path.join(_PROJECT_ROOT, "data")

_projects_mod = None


def _ensure_imported():
    global _projects_mod
    if _projects_mod is not None:
        return
    from services.agent import projects as _projects_mod


def list_project_cards() -> list:
    """项目卡片列表：[{name, chips, platform, description, custom, path}]。"""
    _ensure_imported()
    cards = []
    for name in _projects_mod.list_projects():
        info = _projects_mod.get_project(name)
        if info:
            cards.append({
                'name': info.get('name', name),
                'chips': info.get('chips', ''),
                'platform': info.get('platform', ''),
                'description': info.get('description', ''),
                'custom': bool(info.get('custom', False)),
                'path': info.get('path', ''),
            })
    return cards


def get_project_detail(name: str) -> dict:
    """项目详情（不含内部目录路径）。"""
    _ensure_imported()
    info = _projects_mod.get_project(name)
    if info is None:
        return None
    return {
        'name': info.get('name', name),
        'chips': info.get('chips', ''),
        'platform': info.get('platform', ''),
        'description': info.get('description', ''),
    }


def get_project_memory(name: str) -> dict:
    """项目记忆（frequent_chips / history / notes）。"""
    _ensure_imported()
    return _projects_mod.get_project_memory(name)


def create_project(name: str, chips: str = '', description: str = '', platform: str = '', base_dir: str = '') -> dict:
    """创建新项目。base_dir 非空时建在自定义路径下。"""
    _ensure_imported()
    return _projects_mod.create_project(name, chips=chips, description=description, platform=platform, base_dir=base_dir)


def get_default_projects_dir() -> str:
    """默认项目根目录（前端弹窗显示用）。"""
    _ensure_imported()
    return _projects_mod.get_projects_dir()


def get_project_workspace(name: str) -> str:
    """项目工作目录（供 dsh 会话作 cwd：一个项目 = 一个工作区）。项目不存在返回空串。"""
    _ensure_imported()
    if not name:
        return ""
    try:
        base = _projects_mod._project_base(name)
        return base if os.path.isdir(base) else ""
    except Exception:
        return ""


def delete_project(name: str, remove_files: bool = True) -> dict:
    """删除项目。remove_files=False 仅移出列表（保留磁盘文件）。"""
    _ensure_imported()
    if not name:
        return {"ok": False, "error": "项目名为空"}
    try:
        result = _projects_mod.delete_project(name, remove_files=remove_files)
        return result if isinstance(result, dict) else {"ok": bool(result)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def walk_project_tree(name: str, max_depth: int = 4) -> list:
    """遍历项目文件树，返回嵌套节点 [{name, type: 'dir'|'file', children?}]。

    排除隐藏文件/目录（以 . 开头）和 __pycache__；限 max_depth 层。
    """
    _ensure_imported()
    base = _projects_mod._project_base(name)
    if not os.path.isdir(base):
        return []

    def _walk(dir_path: str, depth: int) -> list:
        if depth >= max_depth:
            return []
        items = []
        try:
            entries = sorted(os.listdir(dir_path))
        except OSError:
            return []
        for entry in entries:
            if entry.startswith('.') or entry == '__pycache__':
                continue
            full = os.path.join(dir_path, entry)
            try:
                is_dir = os.path.isdir(full)
            except OSError:
                continue
            if is_dir:
                items.append({
                    'name': entry,
                    'type': 'dir',
                    'children': _walk(full, depth + 1),
                })
            else:
                items.append({'name': entry, 'type': 'file'})
        return items

    return _walk(base, 0)



def get_project_conversation(name: str) -> dict:
    """读取项目对话历史。返回 {messages, usage}。"""
    _ensure_imported()
    return _projects_mod.get_project_conversation(name)


def save_project_conversation(name: str, messages: list, usage: dict | None = None) -> None:
    """保存项目对话历史。"""
    _ensure_imported()
    _projects_mod.save_project_conversation(name, messages, usage)



def create_project_file(name: str, rel_path: str, content: str = '') -> dict:
    """在项目目录下创建新文件（含子目录自动创建）。

    rel_path 为项目内相对路径；校验路径不穿越项目根目录。
    返回 {ok, path}；失败返回 {ok: False, error}。
    """
    _ensure_imported()
    base = _projects_mod._project_base(name)
    if not os.path.isdir(base):
        return {'ok': False, 'error': f'项目不存在: {name}'}
    # 防路径穿越
    target = os.path.realpath(os.path.join(base, rel_path))
    base_real = os.path.realpath(base)
    if not target.startswith(base_real + os.sep):
        return {'ok': False, 'error': '路径非法'}
    if os.path.exists(target):
        return {'ok': False, 'error': '文件已存在'}
    # 自动创建父目录
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    try:
        with open(target, 'w', encoding='utf-8') as f:
            f.write(content)
        return {'ok': True, 'path': rel_path}
    except OSError as e:
        return {'ok': False, 'error': str(e)}


def read_project_file(name: str, rel_path: str) -> dict:
    """安全读取项目目录下的文件内容。

    rel_path 为项目内的相对路径；用 realpath 校验最终路径必须在项目目录内，
    防止路径穿越（../../../etc/passwd）。
    返回 {ok, content, binary} 或 {ok: False, error}。
    二进制文件（.docx/.pdf/.xlsx 等）不读内容，返回 binary=True。
    """
    _ensure_imported()
    base = _projects_mod._project_base(name)
    if not os.path.isdir(base):
        return {'ok': False, 'error': '项目不存在'}
    target = os.path.realpath(os.path.join(base, rel_path))
    base_real = os.path.realpath(base)
    if not (target == base_real or target.startswith(base_real + os.sep)):
        return {'ok': False, 'error': '路径非法'}
    if not os.path.isfile(target):
        return {'ok': False, 'error': '文件不存在'}

    ext = os.path.splitext(target)[1].lower()
    _BINARY_EXTS = {'.pdf', '.docx', '.doc', '.ppt', '.pptx', '.xls', '.xlsx', '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.zip', '.rar', '.7z', '.exe', '.dll', '.bin', '.dat', '.ico'}
    if ext in _BINARY_EXTS:
        return {'ok': True, 'content': '', 'binary': True, 'ext': ext, 'abs_path': target}

    try:
        with open(target, 'r', encoding='utf-8', errors='ignore') as f:
            return {'ok': True, 'content': f.read(), 'binary': False}
    except OSError as e:
        return {'ok': False, 'error': str(e)}

# -*- coding: utf-8 -*-
"""
多项目工作区

每个项目一个文件夹，存 datasheet/DFT/测试方案/程序/数据。
ChipAgent根据当前项目，加载对应项目的文档知识库。

结构：
  gui/projects/
    <项目名>/
      project.yaml   （项目信息：名称、芯片型号、说明）
      docs/          （datasheet、DFT、测试方案 PDF）
      program/       （测试程序）
      data/          （测试数据）
"""
import os
import json
import yaml
import re
import tempfile

from runtime_config import DATA_DIR, is_within

PROJECTS_DIR = str(DATA_DIR / 'projects')

# Custom-path project registry: {project_name: abs_path}. Default-path projects are omitted.
CUSTOM_PATHS_FILE = os.path.join(PROJECTS_DIR, '.custom_paths.json')
_PROJECT_NAME = re.compile(r"^[^\\/:*?\"<>|\x00-\x1f]{1,80}$")


def _active_projects_dir() -> str:
    """Return the active user's projects directory, or global PROJECTS_DIR when unbound."""
    try:
        from services import user_isolation

        user_key = user_isolation.get_active_user_key()
        if user_key:
            return str(user_isolation.get_user_projects_dir(user_key))
    except Exception:
        pass
    return PROJECTS_DIR


def _active_custom_paths_file() -> str:
    """Return custom-path registry path scoped to the active projects directory."""
    return os.path.join(_active_projects_dir(), '.custom_paths.json')


def _validate_project_name(name):
    value = str(name or "").strip()
    if not _PROJECT_NAME.fullmatch(value) or value in (".", ".."):
        raise ValueError("Project name contains invalid characters or exceeds 80 chars")
    return value


def _load_custom_paths():
    """Load custom-path registry; return empty dict if missing or malformed."""
    try:
        with open(_active_custom_paths_file(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_custom_paths(paths):
    projects_dir = _active_projects_dir()
    custom_file = _active_custom_paths_file()
    os.makedirs(projects_dir, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".custom-paths-", suffix=".tmp", dir=projects_dir)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(paths, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, custom_file)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _project_base(name):
    """Resolve project root: registered custom path if present, otherwise default directory."""
    name = _validate_project_name(name)
    custom = _load_custom_paths().get(name)
    if custom and os.path.isdir(custom):
        return custom
    return os.path.join(_active_projects_dir(), name)


def get_projects_dir():
    """Return active user's default projects root directory."""
    return _active_projects_dir()


def _default_project_info(name):
    return {
        'name': name,
        'chips': '',
        'description': '',
        'platform': '',
    }


def delete_project(name, remove_files=True):
    """删除项目。

    remove_files=True:  连磁盘文件夹一起删（默认路径项目的历史行为）。
    remove_files=False: 仅从项目列表移除登记（自定义路径项目可选这个保留磁盘文件）。
    返回 {'ok': True} 或 {'ok': False, 'error': ...}。
    """
    import shutil
    # 安全校验：name 不能含路径分隔符，防目录穿越
    if not name or '/' in name or '\\' in name or name in ('.', '..'):
        return {'ok': False, 'error': '项目名非法'}
    custom = _load_custom_paths().get(name)
    if custom and os.path.isdir(custom):
        # 自定义路径项目
        if remove_files:
            base = os.path.realpath(custom)
            # Guard: registered path must not be root or projects root
            if base in (os.path.realpath(_active_projects_dir()),) or len(base) <= 3:
                return {'ok': False, 'error': 'Path deletion not allowed'}
            shutil.rmtree(base, ignore_errors=True)
            _purge_dsh_sessions(base)
        _save_custom_paths({k: v for k, v in _load_custom_paths().items() if k != name})
        return {'ok': True}
    projects_dir = _active_projects_dir()
    base = os.path.join(projects_dir, name)
    if not os.path.isdir(base) or not is_within(base, projects_dir):
        return {'ok': False, 'error': 'Project not found'}
    if remove_files:
        shutil.rmtree(base)
        _purge_dsh_sessions(os.path.realpath(base))
    return {'ok': True}


def _purge_dsh_sessions(project_path):
    """删项目时连它的 dsh 会话目录一起清掉。

    会话按工作区路径分桶（sessions/--<路径编码>--/），只删项目文件夹会留下
    会话历史 —— 同名重建时兜底认领/按 cwd 匹配会把旧对话"复活"。
    remove_files=False（仅移出列表）不动会话：用户显式保留了数据。
    """
    import re as _re
    try:
        from runtime_config import SESSION_DIR
        # 引擎编码：连续非法字符压成一个 '-'（D:\ → D-），前后包 '--'
        enc = '--' + _re.sub(r'[^0-9A-Za-z._-]+', '-', str(project_path)).strip('-') + '--'
        bucket = os.path.join(str(SESSION_DIR), enc)
        if os.path.isdir(bucket):
            import shutil as _sh
            import time as _t
            for _ in range(3):
                _sh.rmtree(bucket, ignore_errors=True)
                if not os.path.isdir(bucket):
                    break
                _t.sleep(0.2)  # 引擎可能短暂持有文件句柄，重试两轮
    except Exception:
        pass  # 会话清理失败不阻断项目删除（目录本就可能不存在）


def list_projects():
    """List all project names for the active user (default dir + custom registry, deduplicated)."""
    names = set()
    projects_dir = _active_projects_dir()
    if os.path.isdir(projects_dir):
        for d in os.listdir(projects_dir):
            if os.path.isdir(os.path.join(projects_dir, d)) and not d.startswith('.'):
                names.add(d)
    for name, path in _load_custom_paths().items():
        if os.path.isdir(path):
            names.add(name)
    return sorted(names)


def get_project(name):
    """读取项目信息（含 project.yaml），不存在返回 None"""
    base = _project_base(name)
    if not os.path.isdir(base):
        return None
    info = _default_project_info(name)
    yaml_path = os.path.join(base, 'project.yaml')
    if os.path.exists(yaml_path):
        try:
            with open(yaml_path, 'r', encoding='utf-8') as f:
                loaded = yaml.safe_load(f) or {}
            for k in ('name', 'chips', 'description', 'platform'):
                if loaded.get(k):
                    info[k] = loaded[k]
        except Exception:
            pass
    info['docs_dir'] = os.path.join(base, 'docs')
    info['program_dir'] = os.path.join(base, 'program')
    info['data_dir'] = os.path.join(base, 'data')
    custom = _load_custom_paths().get(name)
    info['custom'] = bool(custom and os.path.isdir(base))
    info['path'] = base
    return info


def create_project(name, chips='', description='', platform='', base_dir=''):
    """Create project folder structure under the active user's projects dir or custom base_dir."""
    name = _validate_project_name(name)
    projects_dir = _active_projects_dir()
    base = os.path.join(projects_dir, name)
    if base_dir:
        base_dir = os.path.abspath(os.path.expanduser(base_dir.strip()))
        if not os.path.isdir(base_dir):
            raise ValueError(f'Target directory does not exist: {base_dir}')
        if os.path.realpath(base_dir) == os.path.realpath(projects_dir):
            raise ValueError('Custom directory cannot match default projects directory')
        try:
            from services import user_isolation

            active_key = user_isolation.get_active_user_key()
            if active_key and not user_isolation.is_user_cwd(base_dir, active_key):
                raise ValueError('Custom base_dir must stay within the current user workspace')
        except ValueError:
            raise
        except Exception:
            pass
        base = os.path.join(base_dir, name)
        if os.path.exists(base) and not os.path.isdir(base):
            raise ValueError(f'Target path is occupied by a file: {base}')
    for sub in ('docs', 'program', 'data'):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    info = {'name': name, 'chips': chips, 'description': description, 'platform': platform}
    with open(os.path.join(base, 'project.yaml'), 'w', encoding='utf-8') as f:
        yaml.safe_dump(info, f, allow_unicode=True, sort_keys=False)
    if base_dir:
        paths = _load_custom_paths()
        paths[name] = base
        _save_custom_paths(paths)
    return info


def ensure_projects_dir():
    os.makedirs(_active_projects_dir(), exist_ok=True)


# ---------- 项目级记忆 ----------

def _project_memory_path(name):
    """项目记忆文件路径"""
    return os.path.join(_project_base(name), 'memory.json')


def get_project_memory(name):
    """读取项目专属记忆，不存在则返回默认结构"""
    path = _project_memory_path(name)
    default = {
        "frequent_chips": {},
        "history": [],
        "notes": [],
        "user_prefs": {},
        "project_prefs": {},
    }
    if not os.path.exists(path):
        return default
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return {**default, **data}
    except Exception:
        return default


def save_project_memory(name, mem):
    """保存项目专属记忆"""
    path = _project_memory_path(name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(mem, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_all_project_memories():
    """读取所有项目的记忆，返回 {项目名: memory_dict}。
    供ChipAgent对话页（未选项目时）访问全部记忆。
    """
    result = {}
    for name in list_projects():
        result[name] = get_project_memory(name)
    return result


def record_project_chip(project_name, chip):
    """在项目记忆中记录一次芯片查询"""
    mem = get_project_memory(project_name)
    if chip:
        mem['frequent_chips'][chip] = mem['frequent_chips'].get(chip, 0) + 1
    save_project_memory(project_name, mem)


def record_project_history(project_name, ask, chip=None):
    """在项目记忆中记录一条查询历史"""
    from datetime import datetime
    mem = get_project_memory(project_name)
    mem['history'].append({
        "ask": ask, "chip": chip,
        "ts": datetime.now().isoformat(),
    })
    mem['history'] = mem['history'][-100:]
    save_project_memory(project_name, mem)



def get_project_conversation(name):
    """读取项目对话历史，返回 {messages, usage}，不存在返回空。"""
    path = os.path.join(_project_base(name), 'conversation.json')
    if not os.path.exists(path):
        return {"messages": [], "usage": None}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        # 兼容旧格式（纯数组）
        if isinstance(data, list):
            return {"messages": data, "usage": None}
        if isinstance(data, dict):
            return {"messages": data.get("messages", []), "usage": data.get("usage")}
        return {"messages": [], "usage": None}
    except Exception:
        return {"messages": [], "usage": None}


def save_project_conversation(name, messages, usage=None):
    """保存项目对话历史。messages: [{role, content, ts?}], usage: {tokens, max_tokens}|None。"""
    path = os.path.join(_project_base(name), 'conversation.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({"messages": messages, "usage": usage}, f, ensure_ascii=False, indent=2)
    except Exception:
        pass



if __name__ == '__main__':
    ensure_projects_dir()
    print("已有项目:", list_projects())
    # 建一个示例项目
    if not os.path.isdir(os.path.join(PROJECTS_DIR, '示例项目')):
        create_project('示例项目', chips='HL850L, IP601', description='示例项目，可删除')
        print("已创建示例项目")
    print("读取示例:", get_project('示例项目'))

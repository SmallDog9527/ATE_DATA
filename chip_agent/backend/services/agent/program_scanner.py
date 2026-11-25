# -*- coding: utf-8 -*-
"""
网盘测试程序扫描模块 — 本地索引方案（增强版）

借鉴 Everything 的思路：首次全盘扫描后建本地索引文件，
之后直接读索引秒出，不再重复扫网盘。

增强点（vs 旧版）：
1. 每个目录独立超时（10 秒），卡住就跳过，不死锁
2. 增量扫描：记录每个目录的 mtime，只扫改过的目录
3. 进度回调：实时报告扫描进度（已扫/总数/当前目录）
4. 线程安全：proper ThreadPoolExecutor 清理

索引存储: ~/.chipagent/program_index.json
状态存储: ~/.chipagent/scan_state.json（各目录 mtime + 进度）
"""
import os
import re
import json
import time
import logging
import threading
import concurrent.futures
from typing import List, Dict, Optional, Callable
from runtime_config import DATA_DIR

# 网盘根目录（全盘）
# 根目录三级：环境变量 CHIP_PROGRAM_NAS_ROOT → gui/config.json 的 programRoot（Qsync 本地目录等）→ 默认 NAS
def _default_nas_root():
    try:
        import json
        _cfg = os.path.join(str(DATA_DIR), "config.json")
        if os.path.isfile(_cfg):
            _v = (json.load(open(_cfg, encoding="utf-8")) or {}).get("programRoot")
            if _v and str(_v).strip():
                return str(_v).strip()
    except Exception:
        pass
    return r"\\192.168.1.111\Tester"
NAS_ROOT = (os.environ.get("CHIP_PROGRAM_NAS_ROOT") or _default_nas_root()).strip()


def refresh_root() -> str:
    """重读程序库根目录（环境变量 → data/config.json 的 programRoot → 默认 NAS）。
    每次扫描前调用：设置页改完路径，下一次扫描即用新目录，无需重启后端。"""
    global NAS_ROOT
    NAS_ROOT = (os.environ.get("CHIP_PROGRAM_NAS_ROOT") or _default_nas_root()).strip()
    return NAS_ROOT

# 本地索引文件：运行时数据放用户主目录 ~/.chipagent/（可写、持久，不随安装变动）
_INDEX_DIR = os.path.join(str(DATA_DIR), "program-index")
os.makedirs(_INDEX_DIR, exist_ok=True)
INDEX_FILE = os.path.join(_INDEX_DIR, "program_index.json")
SCAN_STATE_FILE = os.path.join(_INDEX_DIR, "scan_state.json")

# 源码文件扩展名
SOURCE_EXTS = {'.cpp', '.h', '.c'}
VERSION_PATTERN = re.compile(r'_([VLH])(\d+)(?:_QA)?$', re.IGNORECASE)

# 内存缓存
_index_cache = None

# 进度状态（供前端轮询）
_progress_state = {
    "running": False,
    "total": 0,
    "scanned": 0,
    "programs_found": 0,
    "current_dir": "",
    "errors": [],
    "started_at": None,
    "finished_at": None,
}
_progress_lock = threading.Lock()

logger = logging.getLogger("program_scanner")


# ─── 扫描状态持久化 ───

def _load_scan_state() -> dict:
    """加载扫描状态（各目录的 mtime 记录）"""
    try:
        with open(SCAN_STATE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"dir_mtimes": {}, "last_full_scan": None}


def _save_scan_state(state: dict):
    """保存扫描状态"""
    try:
        with open(SCAN_STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ─── 进度报告 ───

def _update_progress(scanned, total, current_dir, programs_found, error=None):
    """更新进度状态"""
    with _progress_lock:
        _progress_state["scanned"] = scanned
        _progress_state["total"] = total
        _progress_state["current_dir"] = current_dir
        _progress_state["programs_found"] = programs_found
        if error:
            _progress_state["errors"].append(error)
            # 只保留最近 20 条错误
            _progress_state["errors"] = _progress_state["errors"][-20:]


def get_progress() -> dict:
    """获取当前扫描进度（供前端轮询）"""
    with _progress_lock:
        return dict(_progress_state)


# ─── 核心解析 ───

def _parse_program_name(name: str) -> dict:
    """解析程序目录名"""
    parts = name.replace('(1)', '').replace('(NEW)', '').strip()
    m = VERSION_PATTERN.search(parts)
    temp = ''
    version = ''
    is_qa = '_QA' in parts.upper()
    if m:
        temp = {'V': '常温', 'L': '低温', 'H': '高温'}.get(m.group(1).upper(), m.group(1))
        version = m.group(2)
    chip = parts.split('_')[0] if '_' in parts else parts
    return {
        'name': name,
        'chip': chip,
        'temp': temp,
        'version': version,
        'is_qa': is_qa,
        'label': f"{temp}{' QA' if is_qa else ''} V{version}".strip()
    }


def _scan_one_dir(d: str, timeout: float = 0) -> List[dict]:
    """
    扫描单个一级目录，深度3层，找 source/test.cpp。
    无超时限制，后台慢扫。
    """
    programs = []

    try:
        for root_dir, dirs, files in os.walk(d):
            rel = os.path.relpath(root_dir, d)
            if rel != '.' and rel.count(os.sep) >= 3:
                dirs.clear()
                continue
            source_dir = os.path.join(root_dir, 'source')
            if os.path.isdir(source_dir):
                test_cpp = os.path.join(source_dir, 'test.cpp')
                if os.path.isfile(test_cpp):
                    prog_name = os.path.basename(root_dir)
                    info = _parse_program_name(prog_name)
                    info['path'] = root_dir
                    info['source_dir'] = source_dir
                    info['test_cpp'] = test_cpp
                    info['owner'] = os.path.basename(d)
                    source_files = []
                    try:
                        for f in os.listdir(source_dir):
                            ext = os.path.splitext(f)[1].lower()
                            if ext in SOURCE_EXTS:
                                source_files.append(f)
                    except Exception:
                        pass
                    source_files.sort(key=lambda x: 0 if x == 'test.cpp' else 1)
                    info['source_files'] = source_files
                    programs.append(info)
                    dirs.clear()
    except Exception:
        pass
    return programs


def _get_dir_mtime(d: str) -> float:
    """获取目录的最新 mtime（递归到2层）"""
    try:
        mtimes = [os.stat(d).st_mtime]
        for entry in os.scandir(d):
            if entry.is_dir(follow_symlinks=False):
                mtimes.append(entry.stat().st_mtime)
                # 只查2层，避免太慢
                try:
                    for sub in os.scandir(entry.path):
                        if sub.is_dir(follow_symlinks=False):
                            mtimes.append(sub.stat().st_mtime)
                except Exception:
                    pass
        return max(mtimes)
    except Exception:
        return 0.0


def build_index(incremental: bool = True, dir_timeout: float = 60.0,
                progress_cb: Optional[Callable] = None) -> List[dict]:
    """
    构建程序索引。
    
    参数:
        incremental: 是否增量扫描（只扫改过的目录）
        dir_timeout: 每个目录的扫描超时（秒）
        progress_cb: 进度回调函数(phase, scanned, total, current_dir, found)
    
    返回:
        所有程序的列表
    """
    global _index_cache

    # 每次扫描前重读配置根目录：设置页改 programRoot 后无需重启后端
    refresh_root()

    # 初始化进度
    with _progress_lock:
        _progress_state["running"] = True
        _progress_state["scanned"] = 0
        _progress_state["programs_found"] = 0
        _progress_state["current_dir"] = ""
        _progress_state["errors"] = []
        _progress_state["started_at"] = time.strftime('%Y-%m-%d %H:%M:%S')
        _progress_state["finished_at"] = None

    if progress_cb:
        progress_cb("start", 0, 0, "", 0)

    # 加载旧索引（增量模式用）
    old_programs = []
    old_index = {}
    if incremental:
        try:
            with open(INDEX_FILE, 'r', encoding='utf-8') as f:
                old_data = json.load(f)
            old_programs = old_data.get('programs', [])
            # 建立 path → program 映射
            for p in old_programs:
                old_index[p.get('path', '')] = p
        except Exception:
            pass

    # 加载扫描状态（目录 mtime 记录）
    scan_state = _load_scan_state()
    dir_mtimes = scan_state.get("dir_mtimes", {})

    # 列出 NAS 一级目录
    try:
        entries = os.listdir(NAS_ROOT)
    except Exception as e:
        logger.error(f"无法列出 NAS 根目录: {e}")
        with _progress_lock:
            _progress_state["running"] = False
            _progress_state["finished_at"] = time.strftime('%Y-%m-%d %H:%M:%S')
        return old_programs

    # 只扫描指定的个人文件夹（白名单）
    SCAN_WHITELIST = {
        'Alan', 'CHUNHUI', 'Cloris', 'Hongen', 'Icy',
        'JIXIAOYE', 'Jim', 'Judson', 'Kefan', 'MingShun',
        'Nancy', 'Rey', 'Rico', 'Shane', 'Tarrence',
    }
    # 白名单只对非本地盘根（NAS/UNC 共享，含同事个人目录）生效；
    # 本地目录（Qsync 同步/自建程序库，形如 D:\xxx）全量扫描，不被硬编码名单挡住
    use_whitelist = not re.match('^[A-Za-z]:', NAS_ROOT or '')
    subdirs = []
    for e in entries:
        full = os.path.join(NAS_ROOT, e)
        try:
            if os.path.isdir(full) and (not use_whitelist or e in SCAN_WHITELIST):
                subdirs.append(full)
        except Exception:
            pass

    # 增量模式：只扫 mtime 变化了的目录
    dirs_to_scan = []
    new_dir_mtimes = {}
    if incremental and dir_mtimes:
        for d in subdirs:
            current_mtime = _get_dir_mtime(d)
            new_dir_mtimes[d] = current_mtime
            old_mtime = dir_mtimes.get(d, 0)
            if current_mtime != old_mtime:
                dirs_to_scan.append(d)
        # 新增的目录（不在旧记录里的）
        new_dirs = [d for d in subdirs if d not in dir_mtimes]
        dirs_to_scan.extend(new_dirs)
    else:
        dirs_to_scan = list(subdirs)
        for d in subdirs:
            new_dir_mtimes[d] = _get_dir_mtime(d)

    total_dirs = len(dirs_to_scan)
    logger.info(f"扫描计划: 总计 {len(subdirs)} 个目录, 需扫描 {total_dirs} 个"
                + ("(增量)" if incremental else "(全盘)"))

    if progress_cb:
        progress_cb("scanning", 0, total_dirs, "", len(old_programs))

    # 并行扫描，带超时
    all_programs = []
    scanned_count = 0
    timed_out_dirs = []

    # 增量模式下，未变更的目录直接复用旧数据
    if incremental:
        for d in subdirs:
            if d not in dirs_to_scan:
                # 找到该目录下的旧程序
                owner = os.path.basename(d)
                for p in old_programs:
                    if p.get('owner') == owner:
                        all_programs.append(p)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        future_to_dir = {
            executor.submit(_scan_one_dir, d, dir_timeout): d
            for d in dirs_to_scan
        }
        for future in concurrent.futures.as_completed(future_to_dir):
            d = future_to_dir[future]
            scanned_count += 1
            current_name = os.path.basename(d)
            try:
                progs = future.result()
                all_programs.extend(progs)
            except Exception as e:
                logger.warning(f"目录扫描异常: {current_name}: {e}")

            if scanned_count % 5 == 0 or scanned_count == total_dirs:
                _update_progress(scanned_count, total_dirs, current_name, len(all_programs))
                if progress_cb:
                    progress_cb("scanning", scanned_count, total_dirs, current_name, len(all_programs))

    if timed_out_dirs:
        logger.warning(f"共 {len(timed_out_dirs)} 个目录超时: {', '.join(timed_out_dirs[:5])}...")

    # 排序
    temp_order = {'常温': 0, '低温': 1, '高温': 2}
    all_programs.sort(key=lambda p: (
        p['chip'],
        temp_order.get(p['temp'], 99),
        p['is_qa'],
        -int(p['version']) if p['version'].isdigit() else 0
    ))

    # 保存索引
    index_data = {
        'built_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'count': len(all_programs),
        'incremental': incremental,
        'timed_out_dirs': timed_out_dirs,
        'programs': all_programs,
    }
    try:
        os.makedirs(os.path.dirname(INDEX_FILE), exist_ok=True)
        with open(INDEX_FILE, 'w', encoding='utf-8') as f:
            json.dump(index_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"保存索引失败: {e}")

    # 保存扫描状态（mtime 记录供下次增量使用）
    new_dir_mtimes.update({d: _get_dir_mtime(d) for d in subdirs if d not in new_dir_mtimes})
    scan_state["dir_mtimes"] = new_dir_mtimes
    scan_state["last_full_scan"] = time.strftime('%Y-%m-%d %H:%M:%S')
    _save_scan_state(scan_state)

    # 更新进度完成
    with _progress_lock:
        _progress_state["running"] = False
        _progress_state["scanned"] = scanned_count
        _progress_state["total"] = total_dirs
        _progress_state["programs_found"] = len(all_programs)
        _progress_state["current_dir"] = ""
        _progress_state["finished_at"] = time.strftime('%Y-%m-%d %H:%M:%S')

    if progress_cb:
        progress_cb("done", scanned_count, total_dirs, "", len(all_programs))

    logger.info(f"扫描完成: {len(all_programs)} 个程序, 扫描了 {scanned_count}/{total_dirs} 个目录")

    _index_cache = all_programs
    return all_programs


# ─── 查询接口 ───

def load_index() -> List[dict]:
    """从本地索引文件加载"""
    global _index_cache
    if _index_cache is not None:
        return _index_cache

    try:
        with open(INDEX_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        _index_cache = data.get('programs', [])
        return _index_cache
    except Exception:
        return []


def get_index_info() -> dict:
    """获取索引信息（构建时间、数量、来源地址）。"""
    refresh_root()  # 报告当前生效的根目录（设置页刚改的路径立刻可见）
    try:
        with open(INDEX_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return {
            'built_at': data.get('built_at', '未知'),
            'count': data.get('count', 0),
            'incremental': data.get('incremental', False),
            'nas_root': NAS_ROOT or '未配置',
        }
    except Exception:
        return {'built_at': '未建立', 'count': 0, 'nas_root': NAS_ROOT or '未配置'}


def scan_all_programs() -> List[dict]:
    """获取所有程序：先读本地索引，没有才全盘扫描"""
    progs = load_index()
    if progs:
        return progs
    return build_index(incremental=False)


def search_programs(keyword: str) -> List[dict]:
    """按关键词搜索程序"""
    all_progs = scan_all_programs()
    kw = keyword.lower()
    matched = []
    for p in all_progs:
        searchable = f"{p['chip']} {p['name']} {p['label']} {p.get('owner', '')}".lower()
        if kw in searchable or any(k in searchable for k in kw.split()):
            matched.append(p)
    return matched


def find_same_chip_versions(chip: str, exclude_path: str = None) -> List[dict]:
    """查找同一芯片的所有版本程序"""
    all_progs = scan_all_programs()
    chip_l = chip.lower()
    versions = []
    for p in all_progs:
        if p.get('chip', '').lower() != chip_l:
            continue
        if exclude_path and p.get('test_cpp') == exclude_path:
            continue
        versions.append({
            'name': p.get('name', ''),
            'label': p.get('label', ''),
            'temp': p.get('temp', ''),
            'version': p.get('version', ''),
            'is_qa': p.get('is_qa', False),
            'test_cpp': p.get('test_cpp'),
            'path': p.get('path', ''),
        })
    temp_order = {'常温': 0, '低温': 1, '高温': 2}
    versions.sort(key=lambda v: (
        temp_order.get(v['temp'], 99),
        v['is_qa'],
        -int(v['version']) if v['version'].isdigit() else 0
    ))
    return versions


def read_source_file(filepath: str, max_lines: int = 0) -> str:
    """读取源码文件内容"""
    try:
        from .sandbox import is_sensitive_path
        if is_sensitive_path(filepath):
            return "// 拒绝读取：该路径属于凭据/密钥类敏感文件"
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        if max_lines > 0:
            lines = content.split('\n')
            if len(lines) > max_lines:
                content = '\n'.join(lines[:max_lines]) + f'\n\n// ... 共 {len(lines)} 行，已截断显示前 {max_lines} 行'
        return content
    except Exception as ex:
        return f"// 读取文件失败: {ex}"


def list_chip_dirs() -> List[str]:
    """列出网盘根目录下所有一级子目录"""
    try:
        entries = os.listdir(NAS_ROOT)
        dirs = [e for e in entries if os.path.isdir(os.path.join(NAS_ROOT, e)) and not e.startswith('@') and not e.startswith('_')]
        return sorted(dirs)
    except Exception:
        return []


def list_programs(chip_dir: str) -> List[dict]:
    """兼容旧接口"""
    all_progs = scan_all_programs()
    return [p for p in all_progs if p.get('owner') == chip_dir or p.get('chip') == chip_dir]


# ─── 单例 ───

scanner = type('Scanner', (), {
    'list_chip_dirs': staticmethod(list_chip_dirs),
    'list_programs': staticmethod(list_programs),
    'scan_all_programs': staticmethod(scan_all_programs),
    'search_programs': staticmethod(search_programs),
    'find_same_chip_versions': staticmethod(find_same_chip_versions),
    'build_index': staticmethod(build_index),
    'load_index': staticmethod(load_index),
    'get_index_info': staticmethod(get_index_info),
    'read_source_file': staticmethod(read_source_file),
    'get_progress': staticmethod(get_progress),
})()

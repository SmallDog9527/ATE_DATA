# -*- coding: utf-8 -*-
"""
program_service.py — 后端隔离层：把 gui/program_scanner.py 的能力暴露给 FastAPI。

封装测试程序库的搜索、索引信息、源码读取、同芯片版本浏览。
路径安全：源码读取一律按程序名在索引中匹配，不接受客户端传裸路径，避免路径遍历。
"""
import os
import sys
import time

# ── 项目路径（兼容 PyInstaller 冻结环境）──────────────────────────────
if getattr(sys, 'frozen', False):
    _PROJECT_ROOT = sys._MEIPASS
else:
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)
_GUI_DIR = os.path.join(_PROJECT_ROOT, "data")

# ── 延迟导入 ─────────────────────────────────────────────────────
_scanner_mod = None


def _ensure_imported():
    """延迟导入 program_scanner，只导入一次。"""
    global _scanner_mod
    if _scanner_mod is not None:
        return
    from services.agent import program_scanner as _scanner_mod


def search(keyword: str, limit: int = 50) -> dict:
    """按关键词搜索程序库。

    返回 {count, programs:[{name, chip, temp, version, is_qa, label, owner}]}。
    空关键词返回前 limit 条。
    """
    _ensure_imported()
    if keyword and keyword.strip():
        progs = _scanner_mod.search_programs(keyword.strip())
    else:
        progs = _scanner_mod.scan_all_programs()
    # 只暴露安全字段，不暴露 path / test_cpp / source_dir 等内部路径
    safe = []
    for p in progs[:limit]:
        safe.append({
            'name': p.get('name', ''),
            'chip': p.get('chip', ''),
            'temp': p.get('temp', ''),
            'version': p.get('version', ''),
            'is_qa': p.get('is_qa', False),
            'label': p.get('label', ''),
            'owner': p.get('owner', ''),
        })
    return {'count': len(safe), 'programs': safe}


def index_info() -> dict:
    """获取索引信息（构建时间、程序数量）。"""
    _ensure_imported()
    return _scanner_mod.get_index_info()


def rebuild(incremental: bool = True) -> dict:
    """重新扫描程序库并重建索引，返回最新索引信息。
    
    参数:
        incremental: 是否增量扫描（只扫改过的目录）
    """
    _ensure_imported()
    _scanner_mod.build_index(incremental=incremental)
    return _scanner_mod.get_index_info()


def read_source_by_name(name: str) -> dict:
    """按程序名读取 test.cpp 源码。

    先在索引中匹配 name，找到 test_cpp 路径后读取，避免客户端传裸路径。
    返回 {name, source_files, code}；未找到返回 None。
    """
    _ensure_imported()
    if not name:
        return None
    progs = _scanner_mod.scan_all_programs()
    target = None
    for p in progs:
        if p.get('name') == name:
            target = p
            break
    if target is None:
        return None
    test_cpp = target.get('test_cpp')
    code = ''
    if test_cpp:
        code = _scanner_mod.read_source_file(test_cpp)
    return {
        'name': target.get('name', ''),
        'chip': target.get('chip', ''),
        'label': target.get('label', ''),
        'source_files': target.get('source_files', []),
        'code': code,
    }



def same_chip_versions(name: str) -> list:
    """查找同芯片的所有其他版本（不同温度/版本/QA）。"""
    _ensure_imported()
    if not name:
        return []
    progs = _scanner_mod.scan_all_programs()
    target = None
    for p in progs:
        if p.get('name') == name:
            target = p
            break
    if target is None:
        return []
    chip = target.get('chip', '')
    exclude = target.get('test_cpp')
    versions = _scanner_mod.find_same_chip_versions(chip, exclude_path=exclude)
    # 同样只暴露安全字段
    return [{
        'name': v.get('name', ''),
        'label': v.get('label', ''),
        'temp': v.get('temp', ''),
        'version': v.get('version', ''),
        'is_qa': v.get('is_qa', False),
    } for v in versions]

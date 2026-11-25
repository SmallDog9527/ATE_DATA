# -*- coding: utf-8 -*-
"""
programs.py — 测试程序路由。

提供程序库搜索、索引信息、源码读取、同芯片版本列表。

注意：rebuild_index 是重 IO 操作（全盘扫描 NAS），使用后台线程 + 超时保护，
避免阻塞 FastAPI 事件循环导致整个后端卡死。
"""
import asyncio
import logging

from fastapi import APIRouter, Query, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from services import program_service

router = APIRouter(prefix="/api", tags=["programs"])

logger = logging.getLogger("programs")

# 重建索引的状态锁，防止并发重建
_rebuild_lock = asyncio.Lock()
_rebuild_running = False

# ─── 自进化状态端点 ───

def _load_evolution_data():
    """读 dsh 引擎插件 evolution-source 采集的数据（CHIP_HOME/data/evolution/evolution.json）。
    插件进程内定时扫描 dsh 会话日志产出；backend 只读。文件不存在时返回 {}（前端走空态）。"""
    import json
    import os

    try:
        root = os.environ.get('CHIP_HOME') or os.path.abspath(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
        )
        path = os.path.join(root, 'data', 'evolution', 'evolution.json')
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


@router.get("/agent/evolution")
async def evolution_status():
    """获取ChipAgent自进化系统状态（Curator + 技能 + 教训 + 统计）。

    数据链：dsh 插件 evolution-source 扫描会话日志 → data/evolution/*.json → 本端点只读汇总。
    """
    try:
        from services.agent.curator import get_curator_summary
        from services.agent.memory import get_memory
        from services.agent.program_scanner import get_progress

        curator = get_curator_summary()
        memory = get_memory()
        scan_progress = get_progress()
        evo = _load_evolution_data()

        # 自动生成的技能列表
        auto_skills = []
        try:
            from services.agent.curator import get_all_skill_states
            all_states = get_all_skill_states()
            for name, info in all_states.items():
                if name.startswith("自动-"):
                    auto_skills.append({
                        "name": name,
                        "state": info.get("state", "active"),
                        "use_count": info.get("use_count", 0),
                        "last_used": info.get("last_used"),
                    })
        except Exception:
            pass

        # 教训/统计以插件采集数据为准；插件未产出时回退旧 agent_memory（历史兼容，通常为空）
        lessons = evo.get("lessons")
        if lessons is None:
            lessons = memory.get("lessons", [])
        op_stats = evo.get("operation_stats")
        if op_stats is None:
            op_stats = memory.get("operation_stats", {})

        return JSONResponse({
            "ok": True,
            "curator": curator,
            "auto_skills": auto_skills,
            "lessons": lessons[-10:],  # 最近 10 条教训
            "operation_stats": op_stats,
            "last_scan": evo.get("last_scan"),
            "total_scans": evo.get("total_scans", 0),
            "scan_progress": scan_progress,
        })
    except Exception as e:
        logger.error(f"获取自进化状态失败: {e}")
        return JSONResponse({"ok": False, "message": str(e)}, status_code=500)


@router.post("/agent/curator/run")
async def run_curator():
    """手动触发一次 Curator 技能整理。"""
    try:
        from services.agent.curator import curate_skills
        result = curate_skills()
        return JSONResponse({"ok": True, **result})
    except Exception as e:
        return JSONResponse({"ok": False, "message": str(e)}, status_code=500)


@router.get("/programs")
async def search_programs(
    keyword: str = Query(default="", description="搜索关键词（芯片名/程序名/所有者）"),
):
    """搜索测试程序库。空关键词返回前 50 条。"""
    try:
        result = program_service.search(keyword=keyword, limit=50)
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/programs/index-info")
async def get_index_info():
    """获取程序索引信息（构建时间、数量）。"""
    try:
        return JSONResponse(program_service.index_info())
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.post("/programs/rebuild")
async def rebuild_index(incremental: bool = True):
    """重新扫描程序库并重建索引。
    
    后台线程执行，立即返回。前端通过 rebuild-status 轮询进度。
    如果已有重建任务在进行中，直接返回当前状态。
    
    参数:
        incremental: 是否增量扫描（默认 True），只扫改过的目录
    """
    global _rebuild_running
    
    if _rebuild_running:
        return JSONResponse({
            "ok": False,
            "message": "已有重建任务在进行中，请稍后再试",
            "running": True,
        })
    
    _rebuild_running = True

    def _do_rebuild():
        global _rebuild_running
        try:
            program_service.rebuild(incremental=incremental)
        except Exception as e:
            logger.error(f"后台重建索引失败: {e}")
        finally:
            _rebuild_running = False

    import threading
    threading.Thread(target=_do_rebuild, daemon=True).start()

    return JSONResponse({
        "ok": True,
        "running": True,
        "message": "后台扫描已启动，请稍后查看进度",
    })


@router.get("/programs/rebuild-status")
async def rebuild_status():
    """查询重建索引的运行状态和进度。"""
    from services.agent.program_scanner import get_progress
    progress = get_progress()
    return JSONResponse(progress)

@router.get("/programs/{name}/source")
async def get_program_source(
    name: str = Path(description="程序目录名"),
):
    """按程序名读取 test.cpp 源码（后端匹配路径，不接受裸路径）。"""
    try:
        result = program_service.read_source_by_name(name)
        if result is None:
            return JSONResponse({"error": f"未找到程序: {name}"}, status_code=404)
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@router.put("/programs/{name}/source")
async def save_program_source(
    name: str = Path(description="程序目录名"),
):
    """2026-11-03 下线：测试程序库在 NAS，禁止从应用改写源码。
    保留路由只为给旧前端/脚本一个明确报错，而不是 404 静默。"""
    return JSONResponse({"error": "保存功能已下线：测试程序库（NAS）为只读"}, status_code=403)


@router.get("/programs/{name}/versions")
async def get_program_versions(
    name: str = Path(description="程序目录名"),
):
    """获取同芯片的所有其他版本（不同温度/版本/QA）。"""
    try:
        versions = program_service.same_chip_versions(name)
        return JSONResponse({"name": name, "versions": versions})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

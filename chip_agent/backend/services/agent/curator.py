# -*- coding: utf-8 -*-
"""
Curator — 技能生命周期管理（借鉴 Hermes curator.py 的核心状态机）

借鉴 Hermes 的 active → stale → archived 三态模型：
- active: 最近使用过
- stale: 超过 stale_days 天未使用（默认 30 天）
- archived: 超过 archive_days 天未使用（默认 90 天），可恢复

ChipAgent的 Curator 是精简版：
- 只做状态流转判断（纯计算，不调 LLM）
- 不自动删除，归档可恢复
- 每次 chat() 调用时轻量检查，不阻塞
"""
import os
import json
import time
import datetime
import threading

from . import SKILLS_DIR

# 状态文件：现由 dsh 引擎插件 evolution-source 采集写入（CHIP_HOME/data/evolution/），
# backend 只读写同一份。旧位置（backend/services/agent/.skill_state.json）是死链——
# 采集原本挂在已废弃的旧内置 agent 主循环上，对话迁移 dsh 后从未产出过数据。
_ROOT_HINT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))


def _evolution_dir():
    home = os.environ.get('CHIP_HOME') or _ROOT_HINT
    return os.path.join(home, 'data', 'evolution')


STATE_FILE = os.path.join(_evolution_dir(), 'skill_state.json')

# 状态常量
STATE_ACTIVE = "active"
STATE_STALE = "stale"
STATE_ARCHIVED = "archived"

# 默认阈值
DEFAULT_STALE_DAYS = 30
DEFAULT_ARCHIVE_DAYS = 90

# 自动技能前缀（只有自动生成的技能才参与 curator 管理）
AUTO_SKILL_PREFIX = "自动-"

_lock = threading.Lock()


def _load_state():
    """加载技能状态数据"""
    try:
        with open(STATE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"skills": {}, "last_curate_at": None}


def _save_state(state):
    """保存技能状态数据"""
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def record_skill_usage(name):
    """记录一次技能使用（在 detect_skills 匹配到时调用）"""
    with _lock:
        state = _load_state()
        skills = state.get("skills", {})
        entry = skills.get(name, {"state": STATE_ACTIVE, "use_count": 0, "first_used": None, "last_used": None})
        now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
        entry["use_count"] = entry.get("use_count", 0) + 1
        entry["last_used"] = now
        if entry.get("first_used") is None:
            entry["first_used"] = now
        # 使用过一次就确保是 active
        entry["state"] = STATE_ACTIVE
        skills[name] = entry
        state["skills"] = skills
        _save_state(state)


def get_skill_state(name):
    """获取单个技能的状态信息"""
    state = _load_state()
    return state.get("skills", {}).get(name)


def get_all_skill_states():
    """获取所有技能状态"""
    state = _load_state()
    return state.get("skills", {})


def curate_skills(stale_days=DEFAULT_STALE_DAYS, archive_days=DEFAULT_ARCHIVE_DAYS, dry_run=False):
    """
    执行一次技能整理（Curator 核心函数）。
    
    遍历所有被追踪的技能，根据最后使用时间自动流转状态：
    - 超过 archive_days 天未用 → archived
    - 超过 stale_days 天未用 → stale
    - 最近用过 → active
    
    参数:
        stale_days: 超过多少天未用标记为 stale
        archive_days: 超过多少天未用标记为 archived
        dry_run: 如果 True，只返回预览不实际修改
    
    返回:
        {
            "checked": 检查了多少技能,
            "marked_stale": 标记了多少 stale,
            "archived": 标记了多少 archived,
            "reactivated": 重新激活了多少,
            "details": [...详细变更列表...]
        }
    """
    now = datetime.datetime.now()
    stale_cutoff = now - datetime.timedelta(days=stale_days)
    archive_cutoff = now - datetime.timedelta(days=archive_days)

    with _lock:
        state = _load_state()
        skills = state.get("skills", {})
        if not skills:
            return {"checked": 0, "marked_stale": 0, "archived": 0, "reactivated": 0, "details": []}

        counts = {"checked": 0, "marked_stale": 0, "archived": 0, "reactivated": 0}
        details = []

        for name, entry in skills.items():
            # 只管理自动生成的技能（手工技能不参与 curator）
            if not name.startswith(AUTO_SKILL_PREFIX):
                continue

            counts["checked"] += 1
            current_state = entry.get("state", STATE_ACTIVE)
            last_used_str = entry.get("last_used")

            # 解析最后使用时间
            last_used = None
            if last_used_str:
                try:
                    last_used = datetime.datetime.strptime(last_used_str, '%Y-%m-%d %H:%M')
                except ValueError:
                    pass

            # 没有使用记录 → 按创建时间判断
            if last_used is None:
                first_used_str = entry.get("first_used")
                if first_used_str:
                    try:
                        last_used = datetime.datetime.strptime(first_used_str, '%Y-%m-%d %H:%M')
                    except ValueError:
                        pass

            # 锚点：最后使用时间和创建时间都用 now，避免新技能立刻 stale
            anchor = last_used or now

            # 状态流转判断
            new_state = current_state
            if anchor <= archive_cutoff and current_state != STATE_ARCHIVED:
                new_state = STATE_ARCHIVED
                counts["archived"] += 1
            elif anchor <= stale_cutoff and current_state == STATE_ACTIVE:
                new_state = STATE_STALE
                counts["marked_stale"] += 1
            elif anchor > stale_cutoff and current_state == STATE_STALE:
                new_state = STATE_ACTIVE
                counts["reactivated"] += 1

            if new_state != current_state:
                details.append({
                    "name": name,
                    "from": current_state,
                    "to": new_state,
                    "last_used": last_used_str,
                    "anchor_days_ago": (now - anchor).days,
                })
                if not dry_run:
                    entry["state"] = new_state

        if not dry_run:
            state["skills"] = skills
            state["last_curate_at"] = now.strftime('%Y-%m-%d %H:%M')
            _save_state(state)

        return {**counts, "details": details}


def should_curate(interval_hours=24):
    """检查是否应该执行一次 curator（距离上次超过 interval_hours 小时）"""
    state = _load_state()
    last = state.get("last_curate_at")
    if not last:
        return True
    try:
        last_dt = datetime.datetime.strptime(last, '%Y-%m-%d %H:%M')
        diff = datetime.datetime.now() - last_dt
        return diff.total_seconds() >= interval_hours * 3600
    except ValueError:
        return True


def get_curator_summary():
    """获取 curator 摘要（供 UI 展示）"""
    states = get_all_skill_states()
    summary = {STATE_ACTIVE: 0, STATE_STALE: 0, STATE_ARCHIVED: 0}
    for name, entry in states.items():
        s = entry.get("state", STATE_ACTIVE)
        summary[s] = summary.get(s, 0) + 1
    state = _load_state()
    summary["last_curate_at"] = state.get("last_curate_at")
    summary["total_tracked"] = len(states)
    return summary


if __name__ == '__main__':
    print("=== Curator 技能整理 ===")
    print("当前状态:", json.dumps(get_curator_summary(), ensure_ascii=False))
    print()
    print("执行整理预览（dry_run=True）:")
    result = curate_skills(dry_run=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))

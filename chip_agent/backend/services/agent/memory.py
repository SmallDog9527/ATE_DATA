# -*- coding: utf-8 -*-
"""
记忆升级（memory_manager）

在现有 agent_memory.json 基础上扩展：
- 常用芯片（已有）
- 项目偏好（新增）
- 常用文档（新增）
- 对话摘要（新增，供上下文管理用）

向后兼容：旧字段保留，新字段追加。
"""
import os
import json
import threading
from datetime import datetime

MEMORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'agent_memory.json')
DEFAULT_MEMORY = {
    "user_prefs": {},       # 用户偏好
    "frequent_chips": {},   # 常用芯片 {chip: 次数}
    "history": [],          # 历史查询 [{ask, chip, ts}]
    "notes": [],            # 用户备注
    "project_prefs": {},    # 项目偏好 {项目: 偏好}
    "frequent_docs": {},    # 常用文档 {文档名: 次数}
    "conversation_summaries": {},  # 会话摘要 {session_id: 摘要}
}

_lock = threading.Lock()


def _load():
    try:
        with open(MEMORY_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return {**DEFAULT_MEMORY, **data}
    except Exception:
        return dict(DEFAULT_MEMORY)


def _save(mem):
    try:
        with open(MEMORY_FILE, 'w', encoding='utf-8') as f:
            json.dump(mem, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_memory():
    with _lock:
        return _load()


def record_chip(chip):
    """记录一次芯片查询"""
    with _lock:
        mem = _load()
        if chip:
            mem['frequent_chips'][chip] = mem['frequent_chips'].get(chip, 0) + 1
        _save(mem)


def record_history(ask, chip=None):
    """记录一条历史查询（已精简：只存芯片型号，不存用户问题原文）。

    旧版存用户每条问题原文（"你好"、"请用run_python读…"），是日志不是记忆。
    新版只保留最近5个查询涉及的芯片型号，供记忆注入用。
    """
    with _lock:
        mem = _load()
        mem['history'] = mem.get('history', [])
        if chip:
            mem['history'].append({
                "chip": chip,
                "ts": datetime.now().isoformat(),
            })
            # 只保留最近5条
            mem['history'] = mem['history'][-5:]
        _save(mem)


def set_project_pref(project, pref):
    """记录项目偏好"""
    with _lock:
        mem = _load()
        mem['project_prefs'][project] = pref
        _save(mem)


def record_doc(doc_name):
    """记录一次文档访问"""
    with _lock:
        mem = _load()
        mem['frequent_docs'][doc_name] = mem['frequent_docs'].get(doc_name, 0) + 1
        _save(mem)


def set_conversation_summary(session_id, summary):
    """保存会话摘要（供上下文压缩）"""
    with _lock:
        mem = _load()
        mem['conversation_summaries'][session_id] = summary
        mem['conversation_summaries'] = dict(
            list(mem['conversation_summaries'].items())[-20:])  # 只留最近20个
        _save(mem)


def get_conversation_summary(session_id):
    with _lock:
        mem = _load()
        return mem['conversation_summaries'].get(session_id, '')


def add_user_pref(key, value):
    """记录一条用户偏好（从对话中学到的）。
    key: 偏好类型（如 'report_format', 'language', 'work_style'）
    value: 偏好内容
    """
    with _lock:
        mem = _load()
        mem['user_prefs'][key] = value
        _save(mem)


def add_note(note):
    """追加一条用户备注/教训。"""
    with _lock:
        mem = _load()
        mem['notes'].append({"text": note, "ts": datetime.now().isoformat()})
        mem['notes'] = mem['notes'][-30:]  # 最多30条
        _save(mem)


def get_user_prefs():
    """返回所有用户偏好（供 prompt_builder 注入）。"""
    with _lock:
        mem = _load()
        return mem.get('user_prefs', {})


def learn_from_conversation(messages, api_config, agent_callback=None, project_name=None):
    """会话结束后，让大模型回顾对话，提取用户偏好和工作习惯。

    借鉴 Hermes 的 memory 机制：每轮对话后自动总结，
    把学到的偏好写入 memory.json，不需要用户手动操作。

    messages: list of (text, is_ai) — 本轮对话历史
    api_config: dict with api_url, api_key, model
    agent_callback: 可选回调，用于在 GUI 显示学习结果
    project_name: 如果指定，写入项目专属记忆而非全局记忆

    返回: {'prefs': {...}, 'notes': [...], 'soul_suggestion': '...'}
    """
    import urllib.request, ssl

    # 只取最近 10 轮对话（避免太多 token）
    recent = messages[-20:] if len(messages) > 20 else messages
    dialogue = "\n".join(
        f"{'用户' if not is_ai else 'ChipAgent'}: {text[:200]}"
        for text, is_ai in recent
    )

    if len(dialogue.strip()) < 20:
        return {'prefs': {}, 'notes': [], 'soul_suggestion': ''}

    prompt = f"""请回顾以下对话，提取用户偏好和工作习惯。只提取明确的、反复出现的偏好，不要猜测。

对话内容：
{dialogue[:3000]}

请用 JSON 格式回答，包含以下字段：
{{
  "prefs": {{"偏好类型": "偏好内容"}},
  "notes": ["值得记住的教训或规则"],
  "soul_suggestion": "如果发现ChipAgent应该调整的人格措辞，写在这里；没有就空字符串"
}}

规则：
- prefs 只记录用户明确表达过的偏好（如"我喜欢表格输出""用大白话解释"）
- notes 记录工作规则或教训（如"用户要求数据拉取必须一次拿全"）
- soul_suggestion 只在ChipAgent的回应方式需要改进时才填
- 如果对话只是闲聊或没有可提取的偏好，返回空 JSON
- 回答只用 JSON，不要加其他文字"""

    try:
        url = api_config.get('api_url', '')
        key = api_config.get('api_key', '')
        model = api_config.get('model', '')
        if not url or not key:
            return {'prefs': {}, 'notes': [], 'soul_suggestion': ''}

        body = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 800,
        }).encode('utf-8')

        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        })

        sctx = ssl.create_default_context()
        sctx.check_hostname = False
        sctx.verify_mode = ssl.CERT_NONE

        resp = urllib.request.urlopen(req, timeout=15, context=sctx)
        data = json.loads(resp.read())
        content = data['choices'][0]['message']['content'].strip()

        # 提取 JSON（可能被包在 ```json ... ``` 里）
        import re
        m = re.search(r'\{[\s\S]*\}', content)
        if not m:
            return {'prefs': {}, 'notes': [], 'soul_suggestion': ''}
        result = json.loads(m.group())

        # 写入记忆
        prefs = result.get('prefs', {})
        notes = result.get('notes', [])
        soul_sug = result.get('soul_suggestion', '')

        if project_name:
            # 写入项目专属记忆
            import projects as proj
            pmem = proj.get_project_memory(project_name)
            if prefs:
                pmem['user_prefs'].update(prefs)
            if notes:
                for n in notes:
                    pmem['notes'].append({"text": n, "ts": datetime.now().isoformat()})
                pmem['notes'] = pmem['notes'][-30:]
            proj.save_project_memory(project_name, pmem)
        else:
            # 写入全局记忆
            if prefs:
                with _lock:
                    mem = _load()
                    mem['user_prefs'].update(prefs)
                    _save(mem)
            if notes:
                with _lock:
                    mem = _load()
                    for n in notes:
                        mem['notes'].append({"text": n, "ts": datetime.now().isoformat()})
                    mem['notes'] = mem['notes'][-30:]
                    _save(mem)

        return {'prefs': prefs, 'notes': notes, 'soul_suggestion': soul_sug}

    except Exception as e:
        return {'prefs': {}, 'notes': [], 'soul_suggestion': '', 'error': str(e)}


if __name__ == '__main__':
    print("当前记忆:", json.dumps(get_memory(), ensure_ascii=False, indent=1)[:300])
# -*- coding: utf-8 -*-
"""
context.py —— 上下文管理（四步质量过滤 + 相关性筛选 + 头尾保护 + 超限压缩）

借鉴 Hermes ContextCompressor + Anthropic Context Engineering 实践：
  ① 质量过滤 → 去掉 ReAct 中间思考、错误回复、空消息
  ② 相关性筛选 → 从当前问题提关键词，不相关的早期历史跳过
  ③ 头尾保护 → 前2轮 + 后6条始终保留（保证对话连贯性）
  ④ 超限压缩 → 只在超 token 时触发，保留核心决策摘要

关键改进（vs 旧版）：
- 旧版只在 total > max_tokens 时才压缩，30条历史几千 token 直接全发模型
- 新版每次对话都做 ①②③ 三步筛选，即使没超 token 也去掉噪音
"""
import os
import re
import json
import logging

logger = logging.getLogger("agent_context")

# ── 默认配置 ──────────────────────────────────────────────────────────────
DEFAULT_MAX_CONTEXT_TOKENS = 80000    # 上下文 token 预算（自动获取失败时的回退值）
DEFAULT_KEEP_RECENT = 20             # 超限压缩时保留最近 N 轮对话
DEFAULT_SUMMARY_TOKENS = 2000        # 摘要预留 token
COMPANY_CONTEXT_TOKENS = 128000       # 公司 AI 默认上下文窗口

# 四步管理参数
KEEP_HEAD_ROUNDS = 2                 # 头部保护：前 N 轮对话（user-assistant 对）
KEEP_TAIL_MSGS = 6                   # 尾部保护：最后 N 条消息
MIN_RELEVANT_HITS = 1                # 中间历史至少命中几个关键词才保留

# /models 里 context 窗口的常见字段名（各 API 不统一）
_CTX_FIELD_NAMES = ("context_length", "context_window", "max_context_length",
                    "max_context", "context", "max_model_len", "max_tokens")

# 自动获取结果缓存：{api_url: context_tokens}，避免每次对话都调 /models
_ctx_cache = {}


def count_tokens(text: str) -> int:
    """计算文本 token 数。tiktoken 不可用时回退到字符数/3。"""
    if not text:
        return 0
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        return len(text) // 3


def count_messages_tokens(messages: list) -> int:
    """计算消息列表的总 token 数。"""
    total = 0
    for m in messages:
        content = m.get("content", "")
        if isinstance(content, str):
            total += count_tokens(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict):
                    total += count_tokens(part.get("text", ""))
                elif isinstance(part, str):
                    total += count_tokens(part)
        # 工具调用参数也占 token
        for tc in m.get("tool_calls", []):
            total += count_tokens(json.dumps(tc.get("function", {}).get("arguments", "")))
    return total


def _is_trusted_ai(api_url: str, sandbox_cfg: dict) -> bool:
    """判断 api_url 是否公司 AI（信任环境）。"""
    try:
        from urllib.parse import urlparse
        host = (urlparse(api_url).hostname or "").lower()
        trusted = (sandbox_cfg or {}).get("trusted_ai_hosts", []) or []
        return any(h.lower() in host or host == h.lower() for h in trusted)
    except Exception:
        return False


def _fetch_context_from_models(api_url: str, api_key: str) -> int:
    """调 /models 获取上下文窗口。返回 int 或 0（失败）。"""
    if not api_url:
        return 0
    try:
        import httpx
        url = api_url.rstrip('/') + '/models'
        headers = {"Authorization": "Bearer " + (api_key or "")}
        with httpx.Client(timeout=10) as pc:
            r = pc.get(url, headers=headers)
            if r.status_code != 200:
                return 0
            data = r.json()
        # 兼容多种返回结构：data 数组 / 直接数组 / Result.Models
        models = data.get("data", []) if isinstance(data, dict) else data
        if not models and isinstance(data, dict):
            models = data.get("Result", {}).get("Models", [])
        if not isinstance(models, list):
            return 0
        # 取第一个含 context 字段的模型
        for m in models:
            if not isinstance(m, dict):
                continue
            for field in _CTX_FIELD_NAMES:
                v = m.get(field)
                if isinstance(v, int) and v > 0:
                    return v
        return 0
    except Exception:
        return 0


def _read_live_config():
    """实时读 config.json（覆盖传入 config 缓存旧值的问题）。"""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        for _ in range(3):
            here = os.path.dirname(here)
        cfg_path = os.path.join(here, "data", "config.json")
        if os.path.exists(cfg_path):
            with open(cfg_path, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def resolve_context_window(config: dict, api_url: str = None, api_key: str = None) -> int:
    """解析当前应使用的上下文窗口 token 预算。

    优先级：
    1. 手动自定义（config.context_window 顶层，实时读文件兜底）
    2. 公司 AI → COMPANY_CONTEXT_TOKENS (128000)
    3. 自动从 /models 获取（外部 API）
    4. 回退 DEFAULT_MAX_CONTEXT_TOKENS

    config 为 None 时返回默认值。
    """
    config = config or {}
    manual = config.get('context_window')
    if not (isinstance(manual, (int, float)) and manual > 0 and not isinstance(manual, bool)):
        live = _read_live_config()
        manual = live.get('context_window')

    api_url = api_url or config.get('api_url', '')
    api_key = api_key if api_key is not None else config.get('api_key', '')

    if isinstance(manual, (int, float)) and manual > 0 and not isinstance(manual, bool):
        return int(manual)

    if _is_trusted_ai(api_url, config.get('sandbox') or _read_live_config().get('sandbox')):
        return COMPANY_CONTEXT_TOKENS

    global _ctx_cache
    if api_url in _ctx_cache:
        cached = _ctx_cache[api_url]
        if cached > 0:
            return cached
    fetched = _fetch_context_from_models(api_url, api_key)
    if fetched > 0:
        _ctx_cache[api_url] = fetched
        return fetched

    return DEFAULT_MAX_CONTEXT_TOKENS


# ═══════════════════════════════════════════════════════════════════════════
# 四步上下文管理
# ═══════════════════════════════════════════════════════════════════════════

def manage_context(messages: list,
                   max_tokens: int = None,
                   keep_recent: int = DEFAULT_KEEP_RECENT,
                   config: dict = None,
                   api_url: str = None,
                   api_key: str = None,
                   current_question: str = None) -> tuple:
    """
    四步上下文管理：质量过滤 → 相关性筛选 → 头尾保护 → 超限压缩。

    参数：
    messages: 消息列表（含 system 消息）
    max_tokens: 上下文窗口上限（None 时自动解析）
    current_question: 当前用户问题（用于关键词提取做相关性筛选）

    返回: (处理后的消息列表, 摘要文本或None)
    """
    if not messages:
        return messages, None

    if max_tokens is None:
        max_tokens = resolve_context_window(config, api_url, api_key)

    # 压缩阈值：从 config.agent.compress_threshold 读取（0.5~1.0），默认 1.0（即超 100% 才压缩）
    compress_threshold = 1.0
    try:
        _agent_cfg = (config or {}).get('agent', {}) or {}
        _t = _agent_cfg.get('compress_threshold', 1.0)
        compress_threshold = float(_t)
        if compress_threshold < 0.3 or compress_threshold > 1.0:
            compress_threshold = 1.0
    except Exception:
        pass

    # 分离 system 消息（始终保留，不参与筛选）
    system_msgs = [m for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]

    if len(rest) <= 2:
        # 太少不值得处理
        return messages, None

    original_count = len(rest)

    # ── Step 1: 质量过滤 ──
    rest = _quality_filter(rest)
    after_quality = len(rest)

    # ── Step 2: 相关性筛选 ──
    rest = _relevance_filter(rest, current_question)
    after_relevance = len(rest)

    # ── Step 3: 头尾保护 ──
    rest = _head_tail_protect(rest, original_count)
    after_protect = len(rest)

    # 组装结果
    result = list(system_msgs) + rest

    # ── Step 4: 超限压缩（token 超过阈值时触发）──
    total = count_messages_tokens(result)
    summary = None
    trigger = int(max_tokens * compress_threshold)
    if total > trigger:
        logger.info(f"上下文超限: {total} > {trigger} (阈值{compress_threshold:.0%})，启动压缩")
        result, summary = _compress_with_summary(result, max_tokens, keep_recent)

    if original_count != len(rest):
        logger.info(f"上下文筛选: {original_count} → {after_quality}(质量) → {after_relevance}(相关) → {after_protect}(头尾保护) 条")

    return result, summary


def _quality_filter(messages: list) -> list:
    """
    Step 1: 质量过滤 — 去掉对话历史中的噪音。

    清理规则：
    1. ReAct 中间思考：assistant 消息里含 tool_calls 但 content 为空或只有思考过程的
    2. 空内容消息：content 为空字符串
    3. 错误标记消息：含明显错误标记（"出错了"、"抱歉，发生了错误"等）

    注意：保留正常的 assistant 回复（无 tool_calls 的），因为那些是最终回答。
    注意：保留 tool 消息（工具返回结果），因为它们与 tool_calls 配对。
    """
    result = []
    for m in messages:
        role = m.get("role", "")
        content = m.get("content", "")
        has_tool_calls = bool(m.get("tool_calls"))

        # 跳过空内容且无工具调用的消息
        if not has_tool_calls:
            if isinstance(content, str) and not content.strip():
                continue
            if isinstance(content, list) and not any(
                (p.get("text", "") if isinstance(p, dict) else p).strip()
                for p in content if isinstance(p, (dict, str))
            ):
                continue

        # 跳过明显错误回复（但只在纯文本 assistant 消息中检查，不在 tool 结果里检查）
        if role == "assistant" and not has_tool_calls and isinstance(content, str):
            error_markers = [
                "抱歉，发生了错误",
                "抱歉，出错了",
                "出错了，请重试",
            ]
            if any(marker in content for marker in error_markers):
                continue

        result.append(m)

    return result


def _extract_keywords(question: str) -> list:
    """从当前问题中提取关键词（芯片型号、文件名、技术术语等）。

    策略：
    - 提取大写字母开头的型号（如 HL850, IP601, ACC26）
    - 提取中文技术术语（如 良率、批次、测试程序、datasheet）
    - 提取数字相关的词（如批次号、日期）
    - 过滤停用词
    """
    if not question:
        return []

    keywords = set()

    # 1. 芯片型号：大写字母+数字模式（HL850, IP601, ACC26, 1AAY47 等）
    #    注意：\b 在中文上下文中不工作；[\w] 会匹配中文字符，必须用 ASCII 字符类
    for m in re.finditer(r'(?:^|[^A-Za-z0-9])([A-Z]{2,}\d[A-Za-z0-9_-]*|\d[A-Z]+[A-Za-z0-9_-]*)', question):
        keywords.add(m.group(1))

    # 2. 文件名：包含 . 后缀的
    for m in re.finditer(r'(\S+\.(?:xlsx?|docx?|pdf|csv|cpp|c|h|json|py))', question, re.I):
        keywords.add(m.group(1))

    # 3. 中文技术术语
    tech_terms = [
        '良率', '批次', '测试程序', '测试方案', 'datasheet', '原理图',
        '管脚', '引脚', '通道', '继电器', '板卡', '上下文', '记忆',
        '系统提示词', '工作记忆', '长期记忆', '短期记忆',
        '压缩', '摘要', '筛选', '向量',
    ]
    for term in tech_terms:
        if term in question:
            keywords.add(term)

    # 4. 英文技术词（全小写匹配）
    en_terms = ['yield', 'batch', 'test', 'program', 'pin', 'channel', 'relay',
                'context', 'memory', 'scratchpad', 'prompt', 'token']
    q_lower = question.lower()
    for term in en_terms:
        if term in q_lower:
            keywords.add(term)

    # 过滤太短的关键词（1-2个字符的纯数字/字母）
    keywords = {kw for kw in keywords if len(kw) >= 2}

    return list(keywords)


def _message_relevant(msg: dict, keywords: list) -> bool:
    """判断消息是否与当前问题相关（命中关键词）。"""
    if not keywords:
        return True  # 没有关键词时不过滤

    content = msg.get("content", "")
    if isinstance(content, str):
        text = content.lower()
    elif isinstance(content, list):
        text = " ".join(
            (p.get("text", "") if isinstance(p, dict) else str(p)).lower()
            for p in content
        )
    else:
        text = ""

    for kw in keywords:
        if kw.lower() in text:
            return True

    return False


def _relevance_filter(messages: list, current_question: str) -> list:
    """
    Step 2: 相关性筛选 — 中间历史只保留与当前问题相关的。

    策略：
    - 提取当前问题关键词
    - 头尾消息不在此步处理（由 Step 3 头尾保护处理）
    - 中间消息：命中关键词的保留，不命名的跳过
    - 保留 tool 消息（它们与 tool_calls 配对，不能单独删）
    """
    if len(messages) <= KEEP_HEAD_ROUNDS * 2 + KEEP_TAIL_MSGS:
        # 消息太少，不值得筛选
        return messages

    keywords = _extract_keywords(current_question)
    if not keywords:
        # 提取不到关键词，不做筛选（保守策略，不误删）
        return messages

    # 分三段：头部、中间、尾部
    # 头部：前 KEEP_HEAD_ROUNDS 轮（近似为 KEEP_HEAD_ROUNDS*2 条消息）
    head_end = min(KEEP_HEAD_ROUNDS * 2, len(messages) - KEEP_TAIL_MSGS)
    tail_start = max(head_end, len(messages) - KEEP_TAIL_MSGS)

    head = messages[:head_end]
    middle = messages[head_end:tail_start]
    tail = messages[tail_start:]

    # 中间消息做相关性筛选
    filtered_middle = []
    for m in middle:
        role = m.get("role", "")
        # tool 消息：只有前面有相关 assistant(tool_calls) 时才保留
        # assistant 消息：检查是否相关
        # user 消息：检查是否相关
        if role == "tool":
            # tool 消息跟着前一条 assistant 走，不单独判断
            # 但如果前一条已被过滤掉，这条也没意义
            if filtered_middle and filtered_middle[-1].get("role") == "assistant":
                filtered_middle.append(m)
            # 否则跳过（前一条 assistant 被过滤了）
        elif _message_relevant(m, keywords):
            filtered_middle.append(m)
        # else: 跳过不相关的

    return head + filtered_middle + tail


def _head_tail_protect(messages: list, original_count: int) -> list:
    """
    Step 3: 头尾保护 — 确保前几轮和最后几条始终保留。

    相关性筛选可能把头尾也误删了，这一步做兜底。
    实际上 Step 2 已经保留了头尾，这里只做最终确认。
    """
    # Step 2 已经保留了头尾，这里不需要额外操作
    # 如果消息太少（筛选后只剩几条），直接返回
    return messages


def _compress_with_summary(messages: list, max_tokens: int, keep_recent: int) -> tuple:
    """
    Step 4: 超限压缩 — 超过 token 上限时，丢弃早期消息并生成摘要。

    策略（借鉴 Hermes）：
    - 保护 system 消息
    - 保护最后 keep_recent 轮对话
    - 中间的生成摘要后丢弃
    - 摘要注入为一条 user 消息
    """
    system_msgs = [m for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]

    # 找出所有 user 消息的索引
    user_idx = [i for i, m in enumerate(rest) if m.get("role") == "user"]

    if len(user_idx) <= keep_recent:
        # 没有足够的历史可压缩，直接返回
        return messages, None

    # 保留最近 N 轮
    split_at = user_idx[-keep_recent]
    recent = rest[split_at:]
    dropped = rest[:split_at]

    # 为被丢弃的消息生成简洁摘要
    summary = _summarize_dropped(dropped) if dropped else None

    # 组装结果
    result = list(system_msgs)
    if summary:
        result.append({"role": "user", "content": f"[对话摘要] 之前的对话要点:\n{summary}"})
    result.extend(recent)

    new_total = count_messages_tokens(result)
    logger.info(f"压缩完成: {count_messages_tokens(messages)} → {new_total} tokens")
    return result, summary


def _summarize_dropped(messages: list) -> str:
    """为被丢弃的消息生成简洁摘要（只取 user/assistant 对话，排除 tool 噪音）。"""
    parts = []
    for m in messages:
        role = m.get("role", "?")
        # 工具消息是过程噪音，不进摘要
        if role == "tool":
            continue
        content = m.get("content", "")
        if isinstance(content, str):
            # 只取前 200 字符
            parts.append(f"[{role}] {content[:200]}")
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("text"):
                    parts.append(f"[{role}] {part['text'][:200]}")
    summary = "\n".join(parts)
    # 截断摘要
    if len(summary) > DEFAULT_SUMMARY_TOKENS * 3:
        summary = summary[:DEFAULT_SUMMARY_TOKENS * 3] + "\n...[截断]"
    return summary

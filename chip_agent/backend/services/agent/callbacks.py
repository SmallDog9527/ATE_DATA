# -*- coding: utf-8 -*-
"""
callbacks.py —— 类型安全的 Agent 回调协议。

替代原来的字符串 key 字典（self.callbacks = {}），
用 TypedDict 定义回调签名，拼写错误在 IDE 层面就能发现。
"""
from typing import TypedDict, Optional, Callable, Any

# 各回调的签名
ThinkingFn = Callable[[int, int], None]           # (round, total)
ToolStartFn = Callable[[str, dict], None]         # (name, args)
ToolFn = Callable[[str, dict, Any, bool], None]   # (name, args, result, success)
GuidanceFn = Callable[[str], None]                # (msg)
ReconnectingFn = Callable[[int, int], None]       # (elapsed_seconds, max_seconds) 会话超时重连
UsageFn = Callable[[int, int], None]              # (tokens, max_tokens)
ConfirmFn = Callable[[str], bool]                 # (cmd) -> approved
TokenFn = Callable[[str], None]                   # (delta) 逐 token 流式


class AgentCallbacks(TypedDict, total=False):
    """Agent 回调协议 —— 所有字段可选。"""
    on_thinking: ThinkingFn
    on_tool_start: ToolStartFn
    on_tool: ToolFn
    on_guidance: GuidanceFn
    on_reconnecting: ReconnectingFn
    on_usage: UsageFn
    on_confirm: ConfirmFn
    on_token: TokenFn  # 流式响应逐 token 回调


def safe_call(cb: Optional[Callable], *args) -> None:
    """安全调用回调：捕获异常不中断主流程。"""
    if cb is None:
        return
    try:
        cb(*args)
    except Exception:
        pass

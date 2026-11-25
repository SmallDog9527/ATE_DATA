"""OSAT wafer ink rules engine package."""

from app.services.ink_rules.base import (
    BaseInkRule,
    INK_FAIL_BIN,
    INK_FAIL_BIN_NAME,
    InkedDie,
    InkRuleResult,
)
from app.services.ink_rules.registry import (
    DEFAULT_INK_RULE_ID,
    evaluate_ink_rule,
    get_ink_rule,
    list_ink_rules,
    register_ink_rule,
)

__all__ = [
    "BaseInkRule",
    "DEFAULT_INK_RULE_ID",
    "INK_FAIL_BIN",
    "INK_FAIL_BIN_NAME",
    "InkedDie",
    "InkRuleResult",
    "evaluate_ink_rule",
    "get_ink_rule",
    "list_ink_rules",
    "register_ink_rule",
]

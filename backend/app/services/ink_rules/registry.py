"""Registry for OSAT wafer ink rules."""

from typing import Dict, List, Set, Tuple

from app.services.ink_rules.base import BaseInkRule, InkRuleResult
from app.services.ink_rules.chipmore import ChipmoreInkRule

DEFAULT_INK_RULE_ID = "chipmore"

_INK_RULE_REGISTRY: Dict[str, BaseInkRule] = {}


def register_ink_rule(rule: BaseInkRule) -> None:
    """Register an OSAT ink rule implementation by its rule_id."""
    _INK_RULE_REGISTRY[rule.rule_id] = rule


def get_ink_rule(rule_id: str) -> BaseInkRule:
    """Retrieve a registered OSAT ink rule by rule_id."""
    rule = _INK_RULE_REGISTRY.get(rule_id)
    if rule is None:
        available = ", ".join(sorted(_INK_RULE_REGISTRY.keys()))
        raise ValueError(f"Unknown ink rule '{rule_id}'. Available rules: {available}")
    return rule


def list_ink_rules() -> List[Dict]:
    """Return metadata for all registered OSAT ink rules."""
    return [rule.get_metadata() for rule in _INK_RULE_REGISTRY.values()]


def evaluate_ink_rule(
    rule_id: str,
    coords: Dict[Tuple[int, int], int],
    pass_bins: Set[int],
) -> InkRuleResult:
    """Evaluate the specified OSAT ink rule on a wafer map."""
    rule = get_ink_rule(rule_id)
    return rule.evaluate(coords=coords, pass_bins=pass_bins)


# Register built-in OSAT ink rules
register_ink_rule(ChipmoreInkRule())

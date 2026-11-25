"""Base classes and data models for OSAT wafer ink rules."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple

INK_FAIL_BIN = 60
INK_FAIL_BIN_NAME = "bin60_inkfail"


@dataclass
class InkedDie:
    """Represents a single Pass die converted to Ink Fail by an ink rule."""

    x: int
    y: int
    original_bin: int
    matched_rules: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "x": self.x,
            "y": self.y,
            "original_bin": self.original_bin,
            "rules": self.matched_rules,
        }


@dataclass
class InkRuleResult:
    """Aggregated evaluation result of an OSAT ink rule on a wafer."""

    rule_id: str
    rule_name: str
    osat: str
    ink_bin: int
    ink_bin_name: str
    total_dies: int
    original_pass_count: int
    original_fail_count: int
    inked_dies: List[InkedDie] = field(default_factory=list)
    rule_breakdown: Dict[str, int] = field(default_factory=dict)

    @property
    def ink_fail_count(self) -> int:
        return len(self.inked_dies)

    @property
    def ink_fail_pct(self) -> float:
        if self.total_dies <= 0:
            return 0.0
        return round(self.ink_fail_count / self.total_dies * 100.0, 4)

    @property
    def adjusted_pass_count(self) -> int:
        return max(0, self.original_pass_count - self.ink_fail_count)

    @property
    def adjusted_yield_pct(self) -> float:
        if self.total_dies <= 0:
            return 0.0
        return round(self.adjusted_pass_count / self.total_dies * 100.0, 4)

    def to_dict(self) -> Dict:
        return {
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "osat": self.osat,
            "ink_bin": self.ink_bin,
            "ink_bin_name": self.ink_bin_name,
            "total_dies": self.total_dies,
            "original_pass_count": self.original_pass_count,
            "original_fail_count": self.original_fail_count,
            "ink_fail_count": self.ink_fail_count,
            "ink_fail_pct": self.ink_fail_pct,
            "adjusted_pass_count": self.adjusted_pass_count,
            "adjusted_yield_pct": self.adjusted_yield_pct,
            "rule_breakdown": self.rule_breakdown,
            "inked_coords": [d.to_dict() for d in self.inked_dies],
        }


class BaseInkRule(ABC):
    """Abstract base class for an OSAT-level ink rule specification."""

    rule_id: str
    osat: str
    name: str
    description: str
    ink_bin: int = INK_FAIL_BIN
    ink_bin_name: str = INK_FAIL_BIN_NAME
    sub_rules_info: List[Dict[str, str]] = []

    def get_metadata(self) -> Dict:
        return {
            "rule_id": self.rule_id,
            "osat": self.osat,
            "name": self.name,
            "description": self.description,
            "ink_bin": self.ink_bin,
            "ink_bin_name": self.ink_bin_name,
            "sub_rules": self.sub_rules_info,
        }

    @abstractmethod
    def evaluate(
        self,
        coords: Dict[Tuple[int, int], int],
        pass_bins: Set[int],
    ) -> InkRuleResult:
        """Evaluate the ink rule against full-wafer (x, y) -> soft_bin coordinates."""
        raise NotImplementedError

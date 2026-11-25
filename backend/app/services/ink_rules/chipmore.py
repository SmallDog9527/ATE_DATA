"""Chipmore factory GDBN and Regional Fail ink rule implementation.

Implements the Chipmore factory specification:
1. GDBN Overkill rules (row-wise consecutive 10 valid dies, dynamic accumulation,
   skipping existing PAT Fail bin 60):
   - Rule 1: >= 8 Fail dies in 10 consecutive dies (e.g., 8 Fail + 2 Pass)
   - Rule 2: >= 9 Fail dies in 10 consecutive dies (e.g., 9 Fail + 1 Pass)
2. GDBN 3x3 Neighborhood (Nine-Grid / LocalYield) rules:
   - Orthogonal 4 neighbors (A) weight = 1.0, Diagonal 4 neighbors (B) weight = 0.618
   - Rule 1: sum(Fail * Weight) / 8 > 0.5
   - Rule 2: sum(Fail * Weight) / 8 > 0.8 (all 8 surrounding neighbors are Fail)
   - Rule 3 (AUF):
     * A-Type (interior): all 4 orthogonal neighbors are CP Fail
     * B-Type (edge): 1 orthogonal neighbor is wafer Edge (missing), other 3 are CP Fail
     * C-Type (corner edge): 2 adjacent orthogonal neighbors are Edge, other 2 are CP Fail
3. Regional Fail rule:
   - 8-connected Fail cluster with >= 10 Fail dies -> ink all Pass dies within 2 rings
     (Chebyshev distance max(|dx|, |dy|) <= 2) around the cluster.
"""

from collections import deque
from typing import Dict, List, Set, Tuple

from app.services.ink_rules.base import (
    BaseInkRule,
    INK_FAIL_BIN,
    INK_FAIL_BIN_NAME,
    InkedDie,
    InkRuleResult,
)

ORTHOGONAL_OFFSETS: List[Tuple[int, int]] = [(-1, 0), (1, 0), (0, -1), (0, 1)]
DIAGONAL_OFFSETS: List[Tuple[int, int]] = [(-1, -1), (-1, 1), (1, -1), (1, 1)]
NEIGHBORS_8_OFFSETS: List[Tuple[int, int]] = ORTHOGONAL_OFFSETS + DIAGONAL_OFFSETS


class ChipmoreInkRule(BaseInkRule):
    """Complete Chipmore factory GDBN + Regional Fail ink rule."""

    rule_id = "chipmore"
    osat = "Chipmore"
    name = "Chipmore"
    description = (
        "Chipmore GDBN (Overkill 8/10 & 9/10, 3x3 LocalYield >0.5 & >0.8, "
        "AUF A/B/C-Type) + Regional Fail (>=10 connected fails, 2-ring ink)"
    )
    ink_bin = INK_FAIL_BIN
    ink_bin_name = INK_FAIL_BIN_NAME
    sub_rules_info = [
        {
            "id": "overkill_8_10",
            "label": "Overkill 8/10",
            "description": "Row consecutive 10 dies with >=8 Fail (dynamic accumulation, skipping PAT Fail bin 60)",
        },
        {
            "id": "overkill_9_10",
            "label": "Overkill 9/10",
            "description": "Row consecutive 10 dies with >=9 Fail (dynamic accumulation, skipping PAT Fail bin 60)",
        },
        {
            "id": "nine_grid_05",
            "label": "3x3 Weighted >0.5",
            "description": "Sum(Fail * Weight) / 8 > 0.5 with orthogonal=1.0 and diagonal=0.618",
        },
        {
            "id": "nine_grid_08",
            "label": "3x3 Weighted >0.8",
            "description": "Sum(Fail * Weight) / 8 > 0.8 (all 8 surrounding neighbors are Fail)",
        },
        {
            "id": "auf",
            "label": "AUF (A/B/C-Type)",
            "description": "Interior 4-orth Fail (A-Type) or Edge/Corner surrounded by CP Fail & Edge (B/C-Type)",
        },
        {
            "id": "regional_fail",
            "label": "Regional Fail (>=10, 2-Ring)",
            "description": "8-connected Fail cluster >=10 dies -> ink surrounding 2 rings of Pass dies",
        },
    ]

    def _eval_overkill(
        self,
        coords: Dict[Tuple[int, int], int],
        pass_bins: Set[int],
        window_size: int = 10,
        min_fail: int = 8,
        pat_fail_bins: Set[int] = frozenset({INK_FAIL_BIN}),
    ) -> Set[Tuple[int, int]]:
        """Evaluate row-wise Overkill sliding window with dynamic accumulation."""
        rows_by_y: Dict[int, List[Tuple[int, int]]] = {}
        for (x, y), bin_num in coords.items():
            rows_by_y.setdefault(y, []).append((x, bin_num))

        inked: Set[Tuple[int, int]] = set()
        for y, row_items in rows_by_y.items():
            row_items.sort(key=lambda item: item[0])
            # Skip PAT Fail dies (e.g., Bin 60) as required by Chipmore spec
            valid_seq = [(x, y, b) for x, b in row_items if b not in pat_fail_bins]
            if len(valid_seq) < window_size:
                continue

            # Dynamic fail state along the row so newly inked dies count as Fail in subsequent windows
            is_fail_state: Dict[Tuple[int, int], bool] = {
                (x, yy): (b not in pass_bins) for x, yy, b in valid_seq
            }

            for i in range(len(valid_seq) - window_size + 1):
                window = valid_seq[i : i + window_size]
                fail_count = sum(1 for x, yy, _ in window if is_fail_state[(x, yy)])
                if fail_count >= min_fail:
                    for x, yy, _ in window:
                        if not is_fail_state[(x, yy)]:
                            inked.add((x, yy))
                            is_fail_state[(x, yy)] = True

        return inked

    def _eval_nine_grid(
        self,
        coords: Dict[Tuple[int, int], int],
        pass_bins: Set[int],
        threshold: float = 0.5,
        orth_weight: float = 1.0,
        diag_weight: float = 0.618,
    ) -> Set[Tuple[int, int]]:
        """Evaluate 3x3 weighted LocalYield (Nine-Grid) rule."""
        inked: Set[Tuple[int, int]] = set()
        for (x, y), bin_num in coords.items():
            if bin_num not in pass_bins:
                continue

            weighted_fail_sum = 0.0
            for dx, dy in ORTHOGONAL_OFFSETS:
                nb = coords.get((x + dx, y + dy))
                if nb is not None and nb not in pass_bins:
                    weighted_fail_sum += orth_weight
            for dx, dy in DIAGONAL_OFFSETS:
                nb = coords.get((x + dx, y + dy))
                if nb is not None and nb not in pass_bins:
                    weighted_fail_sum += diag_weight

            if (weighted_fail_sum / 8.0) > threshold:
                inked.add((x, y))

        return inked

    def _eval_auf(
        self,
        coords: Dict[Tuple[int, int], int],
        pass_bins: Set[int],
    ) -> Set[Tuple[int, int]]:
        """Evaluate AUF (All-Around Fail) A-Type, B-Type, and C-Type rules."""
        inked: Set[Tuple[int, int]] = set()
        for (x, y), bin_num in coords.items():
            if bin_num not in pass_bins:
                continue

            # Order matches ORTHOGONAL_OFFSETS: 0=Left, 1=Right, 2=Down/Up(y-1), 3=Up/Down(y+1)
            statuses: List[str] = []
            for dx, dy in ORTHOGONAL_OFFSETS:
                nb = coords.get((x + dx, y + dy))
                if nb is None:
                    statuses.append("EDGE")
                elif nb not in pass_bins:
                    statuses.append("FAIL")
                else:
                    statuses.append("PASS")

            if "PASS" in statuses:
                continue

            edge_count = statuses.count("EDGE")
            if edge_count == 0:
                # A-Type: interior die with all 4 orthogonal neighbors failing
                inked.add((x, y))
            elif edge_count == 1:
                # B-Type: edge die with 1 Edge and 3 orthogonal CP Fail neighbors
                inked.add((x, y))
            elif edge_count == 2:
                # C-Type: corner edge die with 2 adjacent Edge neighbors and 2 CP Fail neighbors
                is_opposite_edges = (
                    (statuses[0] == "EDGE" and statuses[1] == "EDGE")
                    or (statuses[2] == "EDGE" and statuses[3] == "EDGE")
                )
                if not is_opposite_edges:
                    inked.add((x, y))

        return inked

    def _eval_regional_fail(
        self,
        coords: Dict[Tuple[int, int], int],
        pass_bins: Set[int],
        min_cluster_size: int = 10,
        rings: int = 2,
    ) -> Set[Tuple[int, int]]:
        """Evaluate Regional Fail rule: >=10 8-connected Fail dies -> ink 2 rings around."""
        fail_coords = {pos for pos, b in coords.items() if b not in pass_bins}
        visited: Set[Tuple[int, int]] = set()
        qualifying_clusters: List[List[Tuple[int, int]]] = []

        for start_pos in fail_coords:
            if start_pos in visited:
                continue
            queue = deque([start_pos])
            visited.add(start_pos)
            component: List[Tuple[int, int]] = []
            while queue:
                cx, cy = queue.popleft()
                component.append((cx, cy))
                for dx, dy in NEIGHBORS_8_OFFSETS:
                    nxt = (cx + dx, cy + dy)
                    if nxt in fail_coords and nxt not in visited:
                        visited.add(nxt)
                        queue.append(nxt)
            if len(component) >= min_cluster_size:
                qualifying_clusters.append(component)

        inked: Set[Tuple[int, int]] = set()
        for component in qualifying_clusters:
            for cx, cy in component:
                for dx in range(-rings, rings + 1):
                    for dy in range(-rings, rings + 1):
                        if dx == 0 and dy == 0:
                            continue
                        target = (cx + dx, cy + dy)
                        if target in coords and coords[target] in pass_bins:
                            inked.add(target)

        return inked

    def evaluate(
        self,
        coords: Dict[Tuple[int, int], int],
        pass_bins: Set[int],
    ) -> InkRuleResult:
        """Run all Chipmore ink sub-rules against original wafer map and return union result."""
        total_dies = len(coords)
        original_pass_count = sum(1 for b in coords.values() if b in pass_bins)
        original_fail_count = total_dies - original_pass_count

        sub_results: Dict[str, Set[Tuple[int, int]]] = {
            "Overkill 8/10": self._eval_overkill(coords, pass_bins, window_size=10, min_fail=8),
            "Overkill 9/10": self._eval_overkill(coords, pass_bins, window_size=10, min_fail=9),
            "3x3 Weighted >0.5": self._eval_nine_grid(coords, pass_bins, threshold=0.5),
            "3x3 Weighted >0.8": self._eval_nine_grid(coords, pass_bins, threshold=0.8),
            "AUF (A/B/C-Type)": self._eval_auf(coords, pass_bins),
            "Regional Fail (>=10, 2-Ring)": self._eval_regional_fail(coords, pass_bins, min_cluster_size=10, rings=2),
        }

        rule_breakdown = {label: len(matched) for label, matched in sub_results.items()}

        die_to_rules: Dict[Tuple[int, int], List[str]] = {}
        for label, matched in sub_results.items():
            for pos in matched:
                die_to_rules.setdefault(pos, []).append(label)

        inked_dies = [
            InkedDie(
                x=x,
                y=y,
                original_bin=coords[(x, y)],
                matched_rules=rules,
            )
            for (x, y), rules in sorted(die_to_rules.items())
        ]

        return InkRuleResult(
            rule_id=self.rule_id,
            rule_name=self.name,
            osat=self.osat,
            ink_bin=self.ink_bin,
            ink_bin_name=self.ink_bin_name,
            total_dies=total_dies,
            original_pass_count=original_pass_count,
            original_fail_count=original_fail_count,
            inked_dies=inked_dies,
            rule_breakdown=rule_breakdown,
        )

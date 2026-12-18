"""Policy bundle coverage matrix by decision, risk, and capability.

A bundle lists every tool under allow, approval required, or deny.
Reviewing that list tool by tool hides the shape: how much of the
catalog needs a person, whether any high risk tool sits in allow, and
which capabilities drive the approval queue. This coverage report
folds bundle entries into a decision by risk matrix, capability
counts per decision, and the specific entries that break the expected
shape, such as critical or unknown tools allowed without approval.

The report reads entry dicts or bundle objects, so it works on a
saved bundle file as well as a freshly built one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

DECISIONS = ("allow", "approval_required", "deny")
LEVELS = ("low", "medium", "high", "critical", "unknown")


@dataclass(frozen=True)
class CoverageReport:
    """Decision by risk matrix and shape violations for one bundle."""

    total: int
    matrix: dict[str, dict[str, int]] = field(default_factory=dict)
    capability_by_decision: dict[str, dict[str, int]] = field(default_factory=dict)
    violations: tuple[str, ...] = ()

    @property
    def approval_share(self) -> float | None:
        if not self.total:
            return None
        return self.matrix.get("approval_required", {}).get("total", 0) / self.total

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "matrix": self.matrix,
            "capability_by_decision": self.capability_by_decision,
            "approval_share": self.approval_share,
            "violations": list(self.violations),
        }

    def to_markdown(self) -> str:
        lines = ["## Policy coverage", "", f"Tools: {self.total}."]
        for decision in DECISIONS:
            row = self.matrix.get(decision, {})
            lines.append(f"- {decision}: {row.get('total', 0)}")
        for violation in self.violations:
            lines.append(f"- violation: {violation}")
        return "\n".join(lines) + "\n"


def _entry_rows(bundle: Any) -> list[Mapping[str, Any]]:
    if isinstance(bundle, Mapping):
        rows = bundle.get("entries", [])
    else:
        rows = getattr(bundle, "entries", [])
    normalized: list[Mapping[str, Any]] = []
    for row in rows:
        if isinstance(row, Mapping):
            normalized.append(row)
        elif hasattr(row, "as_dict"):
            normalized.append(row.as_dict())
        else:
            normalized.append({
                "name": getattr(row, "name", "unknown"),
                "decision": getattr(row, "decision", "unknown"),
                "level": getattr(row, "level", "unknown"),
                "capabilities": list(getattr(row, "capabilities", ())),
                "unknown": getattr(row, "unknown", False),
            })
    return normalized


def policy_coverage(bundle: Any) -> CoverageReport:
    """Fold bundle entries into a coverage matrix with violations."""
    rows = _entry_rows(bundle)
    matrix: dict[str, dict[str, int]] = {
        decision: {level: 0 for level in LEVELS} | {"total": 0}
        for decision in DECISIONS
    }
    capabilities: dict[str, dict[str, int]] = {decision: {} for decision in DECISIONS}
    violations: list[str] = []
    for row in rows:
        name = str(row.get("name", "unknown"))
        decision = str(row.get("decision", "unknown"))
        level = str(row.get("level", "unknown"))
        if decision not in DECISIONS:
            violations.append(f"{name} has unknown decision {decision}")
            continue
        if level not in LEVELS:
            level = "unknown"
        matrix[decision][level] += 1
        matrix[decision]["total"] += 1
        caps = row.get("capabilities") or []
        if isinstance(caps, Iterable) and not isinstance(caps, str):
            for capability in caps:
                key = str(capability)
                capabilities[decision][key] = capabilities[decision].get(key, 0) + 1
        if decision == "allow" and level in ("critical", "high"):
            violations.append(f"{name} is {level} risk but allowed without approval")
        if decision == "allow" and row.get("unknown"):
            violations.append(f"{name} is undeclared but allowed without approval")
    return CoverageReport(
        total=len(rows),
        matrix=matrix,
        capability_by_decision={
            decision: dict(sorted(counts.items()))
            for decision, counts in capabilities.items()
        },
        violations=tuple(sorted(violations)),
    )

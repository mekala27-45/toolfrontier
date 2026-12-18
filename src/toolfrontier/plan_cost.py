"""Plan cost breakdown by tool risk and approval burden.

A discovery plan reports one total cost. That number hides where the
cost sits: cheap read only steps, one expensive destructive step, or
steps that each need a person to approve before they run. This report
folds plan steps joined with catalog risk into cost by risk level,
approval burden, and the single most expensive step, so a plan can be
argued about step by step instead of as one scalar.

Steps name tools. Risk comes from the same capability scoring the
policy bundle uses, applied to catalog definitions supplied by the
caller. A step naming a tool absent from the catalog is counted as
unknown risk, never assumed cheap or safe.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .capability_risk import score_tool


@dataclass(frozen=True)
class PlanStepCost:
    """One plan step with its cost and risk placement."""

    tool: str
    cost: float
    level: str
    requires_approval: bool

    def to_dict(self) -> dict:
        return {
            "tool": self.tool,
            "cost": self.cost,
            "level": self.level,
            "requires_approval": self.requires_approval,
        }


@dataclass(frozen=True)
class PlanCostReport:
    """Cost shape of one discovery plan."""

    steps: tuple[PlanStepCost, ...]
    cost_by_level: dict[str, float] = field(default_factory=dict)

    @property
    def total_cost(self) -> float:
        return sum(step.cost for step in self.steps)

    @property
    def approval_steps(self) -> int:
        return sum(1 for step in self.steps if step.requires_approval)

    @property
    def approval_cost_share(self) -> float | None:
        total = self.total_cost
        if not total:
            return None
        return sum(s.cost for s in self.steps if s.requires_approval) / total

    @property
    def most_expensive(self) -> PlanStepCost | None:
        return max(self.steps, key=lambda step: step.cost, default=None)

    def to_dict(self) -> dict:
        expensive = self.most_expensive
        return {
            "step_count": len(self.steps),
            "total_cost": self.total_cost,
            "cost_by_level": self.cost_by_level,
            "approval_steps": self.approval_steps,
            "approval_cost_share": self.approval_cost_share,
            "most_expensive": expensive.to_dict() if expensive else None,
            "steps": [step.to_dict() for step in self.steps],
        }

    def to_markdown(self) -> str:
        lines = [
            "## Plan cost breakdown",
            "",
            f"Steps: {len(self.steps)}. Total cost: {self.total_cost:g}. "
            f"Approval steps: {self.approval_steps}.",
        ]
        for level, cost in sorted(self.cost_by_level.items()):
            lines.append(f"- {level}: {cost:g}")
        return "\n".join(lines) + "\n"


def _step_rows(plan: Any) -> list[tuple[str, float]]:
    if isinstance(plan, Mapping):
        raw_steps = plan.get("steps", [])
    else:
        raw_steps = getattr(plan, "steps", [])
    rows: list[tuple[str, float]] = []
    for step in raw_steps:
        if isinstance(step, str):
            rows.append((step, 1.0))
        elif isinstance(step, Mapping):
            name = step.get("tool", step.get("name"))
            cost = step.get("cost", 1.0)
            if not isinstance(name, str) or not name:
                raise ValueError("plan steps need a tool name")
            if isinstance(cost, bool) or not isinstance(cost, int | float) or cost < 0:
                raise ValueError("plan step cost must be a non negative number")
            rows.append((name, float(cost)))
        else:
            raise ValueError("plan steps must be names or mappings")
    return rows


def plan_cost_report(
    plan: Any,
    catalog: Iterable[Mapping[str, Any]],
) -> PlanCostReport:
    """Break plan cost down by scored tool risk and approval burden."""
    risk_by_name: dict[str, Any] = {}
    for tool in catalog:
        risk = score_tool(tool)
        risk_by_name[risk.name] = risk
    steps: list[PlanStepCost] = []
    cost_by_level: dict[str, float] = {}
    for name, cost in _step_rows(plan):
        risk = risk_by_name.get(name)
        level = risk.level if risk else "unknown"
        approval = bool(risk.requires_approval) if risk else True
        steps.append(PlanStepCost(name, cost, level, approval))
        cost_by_level[level] = cost_by_level.get(level, 0.0) + cost
    return PlanCostReport(tuple(steps), dict(sorted(cost_by_level.items())))

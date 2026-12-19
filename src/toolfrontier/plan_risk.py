"""Plan risk report over scored plan steps.

Catalog risk scores tools. Plan risk scores the sequence a planner
actually chose: cumulative risk, the riskiest step, approval steps
in order, and whether risk concentrates early, where a wrong step
compounds, or late, where it can still be stopped.

Steps are tool definitions as scored by capability risk. The report
adds sequence judgment only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .capability_risk import score_tool


@dataclass(frozen=True)
class PlanRiskReport:
    """Risk shape across one plan sequence."""

    steps: int
    total_score: int
    max_step_score: int
    riskiest_step: str | None
    approval_steps: tuple[int, ...] = field(default_factory=tuple)
    early_risk_share: float | None = None

    @property
    def mean_score(self) -> float | None:
        if not self.steps:
            return None
        return self.total_score / self.steps

    def to_dict(self) -> dict:
        return {
            "steps": self.steps,
            "total_score": self.total_score,
            "mean_score": self.mean_score,
            "max_step_score": self.max_step_score,
            "riskiest_step": self.riskiest_step,
            "approval_steps": list(self.approval_steps),
            "early_risk_share": self.early_risk_share,
        }

    def to_markdown(self) -> str:
        return (
            "## Plan risk\n\n"
            f"Steps: {self.steps}. Total score: {self.total_score}. "
            f"Riskiest step: {self.riskiest_step}. Approval steps: "
            f"{len(self.approval_steps)}.\n"
        )


def plan_risk_report(
    steps: Iterable[Mapping[str, Any]],
) -> PlanRiskReport:
    """Fold scored plan steps into sequence risk measures."""
    scores: list[int] = []
    names: list[str] = []
    approval: list[int] = []
    for index, step in enumerate(steps):
        risk = score_tool(step)
        scores.append(risk.score)
        names.append(risk.name)
        if risk.requires_approval:
            approval.append(index)
    total = sum(scores)
    riskiest = None
    if scores:
        riskiest = names[max(range(len(scores)), key=lambda i: scores[i])]
    early_share = None
    if total > 0 and len(scores) > 1:
        half = len(scores) // 2
        early_share = sum(scores[:half]) / total
    return PlanRiskReport(
        steps=len(scores),
        total_score=total,
        max_step_score=max(scores, default=0),
        riskiest_step=riskiest,
        approval_steps=tuple(approval),
        early_risk_share=early_share,
    )

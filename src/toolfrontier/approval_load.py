"""Approval load report over catalog approval requirements.

Approval policy fails two ways: too little review on risky tools,
and so much review that approvers rubber stamp. Load measures the
second: share of tools requiring approval, approval steps per plan
shape, and the capabilities driving approvals.

Requirements come from capability scoring as declared. The report
sizes review load, it does not set policy.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .capability_risk import score_tool


@dataclass(frozen=True)
class ApprovalLoadReport:
    """Approval requirement shape across a catalog."""

    total_tools: int
    requiring_approval: tuple[str, ...] = ()
    drivers: dict[str, int] = field(default_factory=dict)

    @property
    def approval_share(self) -> float | None:
        if not self.total_tools:
            return None
        return len(self.requiring_approval) / self.total_tools

    @property
    def top_driver(self) -> str | None:
        if not self.drivers:
            return None
        return max(self.drivers, key=lambda name: (self.drivers[name], name))

    def to_dict(self) -> dict:
        return {
            "total_tools": self.total_tools,
            "requiring_approval": list(self.requiring_approval),
            "approval_share": self.approval_share,
            "drivers": self.drivers,
            "top_driver": self.top_driver,
        }

    def to_markdown(self) -> str:
        share = self.approval_share
        share_text = "n/a" if share is None else f"{share:.1%}"
        return (
            "## Approval load\n\n"
            f"Tools: {self.total_tools}. Requiring approval: "
            f"{len(self.requiring_approval)} ({share_text}). "
            f"Top driver: {self.top_driver}.\n"
        )


def approval_load_report(
    catalog: Iterable[Mapping[str, Any]],
) -> ApprovalLoadReport:
    """Fold scored approval requirements into load measures."""
    requiring: list[str] = []
    drivers: dict[str, int] = {}
    total = 0
    for tool in catalog:
        risk = score_tool(tool)
        total += 1
        if risk.requires_approval:
            requiring.append(risk.name)
            for capability in set(risk.capabilities):
                drivers[capability] = drivers.get(capability, 0) + 1
    return ApprovalLoadReport(
        total_tools=total,
        requiring_approval=tuple(sorted(requiring)),
        drivers=dict(sorted(drivers.items())),
    )

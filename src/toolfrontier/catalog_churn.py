"""Catalog churn report between two tool catalog snapshots.

Snapshot diff names changed tools. Churn rates the change: how much
of the catalog turned over, which capabilities entered or left, and
whether risk mass grew. A catalog churning a third of its tools each
release needs approval policy revalidation, not just new approvals.

Tools match by name. A renamed tool reads as one removal and one
addition, which the churn count states plainly.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .capability_risk import score_tool


@dataclass(frozen=True)
class CatalogChurnReport:
    """Turnover shape between two catalogs."""

    before: int
    after: int
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    kept: int = 0
    capabilities_gained: tuple[str, ...] = ()
    capabilities_lost: tuple[str, ...] = ()
    risk_before: int = 0
    risk_after: int = 0

    @property
    def churn_share(self) -> float | None:
        base = max(self.before, self.after)
        if not base:
            return None
        return (len(self.added) + len(self.removed)) / base

    def to_dict(self) -> dict:
        return {
            "before": self.before,
            "after": self.after,
            "added": list(self.added),
            "removed": list(self.removed),
            "kept": self.kept,
            "churn_share": self.churn_share,
            "capabilities_gained": list(self.capabilities_gained),
            "capabilities_lost": list(self.capabilities_lost),
            "risk_before": self.risk_before,
            "risk_after": self.risk_after,
        }

    def to_markdown(self) -> str:
        return (
            "## Catalog churn\n\n"
            f"Before: {self.before}. After: {self.after}. "
            f"Added: {len(self.added)}. Removed: {len(self.removed)}. "
            f"Risk mass {self.risk_before} to {self.risk_after}.\n"
        )


def _index(catalog: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    indexed = {}
    for tool in catalog:
        risk = score_tool(tool)
        indexed[risk.name] = risk
    return indexed


def catalog_churn_report(
    before: Iterable[Mapping[str, Any]],
    after: Iterable[Mapping[str, Any]],
) -> CatalogChurnReport:
    """Compare two catalogs into turnover and risk movement."""
    before_index = _index(before)
    after_index = _index(after)
    added = tuple(sorted(set(after_index) - set(before_index)))
    removed = tuple(sorted(set(before_index) - set(after_index)))
    before_caps = {
        capability
        for risk in before_index.values()
        for capability in risk.capabilities
    }
    after_caps = {
        capability
        for risk in after_index.values()
        for capability in risk.capabilities
    }
    return CatalogChurnReport(
        before=len(before_index),
        after=len(after_index),
        added=added,
        removed=removed,
        kept=len(set(before_index) & set(after_index)),
        capabilities_gained=tuple(sorted(after_caps - before_caps)),
        capabilities_lost=tuple(sorted(before_caps - after_caps)),
        risk_before=sum(risk.score for risk in before_index.values()),
        risk_after=sum(risk.score for risk in after_index.values()),
    )

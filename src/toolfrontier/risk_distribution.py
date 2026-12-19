"""Risk distribution report over a scored tool catalog.

Approval policy is usually written against the riskiest tool in the
catalog. Distribution shows whether that tool is an outlier or the
catalog norm: level counts, score percentiles, and the share of
tools above an approval threshold. A catalog where half the tools
need approval has a policy problem, not a tool problem.

Scores come from the existing capability scoring. This report adds
no new scoring judgment.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .capability_risk import score_tool


@dataclass(frozen=True)
class RiskDistributionReport:
    """Score and level shape across a catalog."""

    total_tools: int
    by_level: dict[str, int] = field(default_factory=dict)
    median_score: float | None = None
    p90_score: float | None = None
    above_threshold: tuple[str, ...] = ()
    threshold: int = 40

    @property
    def above_share(self) -> float | None:
        if not self.total_tools:
            return None
        return len(self.above_threshold) / self.total_tools

    def to_dict(self) -> dict:
        return {
            "total_tools": self.total_tools,
            "by_level": self.by_level,
            "median_score": self.median_score,
            "p90_score": self.p90_score,
            "threshold": self.threshold,
            "above_threshold": list(self.above_threshold),
            "above_share": self.above_share,
        }

    def to_markdown(self) -> str:
        share = self.above_share
        share_text = "n/a" if share is None else f"{share:.1%}"
        return (
            "## Risk distribution\n\n"
            f"Tools: {self.total_tools}. Above threshold {self.threshold}: "
            f"{len(self.above_threshold)} ({share_text}).\n"
        )


def risk_distribution_report(
    catalog: Iterable[Mapping[str, Any]],
    *,
    threshold: int = 40,
) -> RiskDistributionReport:
    """Fold scored catalog risk into level and percentile measures."""
    by_level: dict[str, int] = {}
    scores: list[int] = []
    above: list[tuple[int, str]] = []
    total = 0
    for tool in catalog:
        risk = score_tool(tool)
        total += 1
        by_level[risk.level] = by_level.get(risk.level, 0) + 1
        scores.append(risk.score)
        if risk.score >= threshold:
            above.append((risk.score, risk.name))
    scores.sort()
    p90 = None
    if scores:
        index = min(int(0.9 * len(scores)), len(scores) - 1)
        p90 = float(scores[index])
    above.sort(key=lambda pair: (-pair[0], pair[1]))
    return RiskDistributionReport(
        total_tools=total,
        by_level=dict(sorted(by_level.items())),
        median_score=statistics.median(scores) if scores else None,
        p90_score=p90,
        above_threshold=tuple(name for _, name in above),
        threshold=threshold,
    )

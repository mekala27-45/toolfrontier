"""Unknown tool report over catalog scoring gaps.

A tool the scorer cannot classify is not a safe tool. It is an
unread one. This report names catalog tools scoring as unknown,
their share, and whether unknown tools carry approval requirements
anyway, so classification gaps get closed instead of inherited.

Unknown comes from capability scoring as declared. A tool with a
rich description and no matched capability may be novel, not safe.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .capability_risk import score_tool


@dataclass(frozen=True)
class UnknownToolReport:
    """Classification gap shape across a catalog."""

    total_tools: int
    unknown_tools: tuple[str, ...] = ()
    unknown_requiring_approval: tuple[str, ...] = ()
    known_levels: dict[str, int] = field(default_factory=dict)

    @property
    def unknown_share(self) -> float | None:
        if not self.total_tools:
            return None
        return len(self.unknown_tools) / self.total_tools

    def to_dict(self) -> dict:
        return {
            "total_tools": self.total_tools,
            "unknown_tools": list(self.unknown_tools),
            "unknown_share": self.unknown_share,
            "unknown_requiring_approval": list(self.unknown_requiring_approval),
            "known_levels": self.known_levels,
        }

    def to_markdown(self) -> str:
        share = self.unknown_share
        share_text = "n/a" if share is None else f"{share:.1%}"
        return (
            "## Unknown tools\n\n"
            f"Tools: {self.total_tools}. Unknown: "
            f"{len(self.unknown_tools)} ({share_text}).\n"
        )


def unknown_tool_report(
    catalog: Iterable[Mapping[str, Any]],
) -> UnknownToolReport:
    """Fold scored catalog gaps into unknown tool measures."""
    unknown: list[str] = []
    unknown_approval: list[str] = []
    known_levels: dict[str, int] = {}
    total = 0
    for tool in catalog:
        risk = score_tool(tool)
        total += 1
        if risk.unknown:
            unknown.append(risk.name)
            if risk.requires_approval:
                unknown_approval.append(risk.name)
        else:
            known_levels[risk.level] = known_levels.get(risk.level, 0) + 1
    return UnknownToolReport(
        total_tools=total,
        unknown_tools=tuple(sorted(unknown)),
        unknown_requiring_approval=tuple(sorted(unknown_approval)),
        known_levels=dict(sorted(known_levels.items())),
    )

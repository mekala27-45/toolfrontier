"""Capability adoption report over a tool catalog.

Risk scoring names what one tool can do. Adoption shows what the
whole catalog can do: the share of tools carrying each capability,
the capabilities concentrated in a few tools, and the tools stacking
several high risk capabilities at once, which are the ones an
approval policy should meet first.

Counts come from declared capabilities as scored. A capability no
tool declares can still exist in an implementation, and this report
cannot see it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .capability_risk import score_tool

HIGH_RISK = frozenset({
    "shell_exec",
    "credential_access",
    "payment",
    "delete",
})


@dataclass(frozen=True)
class CapabilityAdoptionReport:
    """Capability spread and stacking across a catalog."""

    total_tools: int
    adoption: dict[str, int] = field(default_factory=dict)
    stacked_tools: tuple[tuple[str, int], ...] = ()

    def share(self, capability: str) -> float | None:
        if not self.total_tools:
            return None
        return self.adoption.get(capability, 0) / self.total_tools

    @property
    def most_common(self) -> str | None:
        if not self.adoption:
            return None
        return max(self.adoption, key=lambda c: (self.adoption[c], c))

    def to_dict(self) -> dict:
        return {
            "total_tools": self.total_tools,
            "adoption": self.adoption,
            "most_common": self.most_common,
            "stacked_tools": [list(pair) for pair in self.stacked_tools],
        }

    def to_markdown(self) -> str:
        lines = [
            "## Capability adoption",
            "",
            f"Tools: {self.total_tools}. Capabilities seen: {len(self.adoption)}. "
            f"Stacked high risk tools: {len(self.stacked_tools)}.",
            "",
        ]
        for capability, count in sorted(self.adoption.items(), key=lambda kv: -kv[1]):
            lines.append(f"- {capability}: {count}")
        return "\n".join(lines) + "\n"


def capability_adoption_report(
    catalog: Iterable[Mapping[str, Any]],
    *,
    stack_threshold: int = 2,
) -> CapabilityAdoptionReport:
    """Fold scored catalog capabilities into adoption counts."""
    if stack_threshold < 1:
        raise ValueError("stack_threshold must be at least 1")
    adoption: dict[str, int] = {}
    stacked: list[tuple[str, int]] = []
    total = 0
    for tool in catalog:
        risk = score_tool(tool)
        total += 1
        for capability in set(risk.capabilities):
            adoption[capability] = adoption.get(capability, 0) + 1
        high = len(set(risk.capabilities) & HIGH_RISK)
        if high >= stack_threshold:
            stacked.append((risk.name, high))
    stacked.sort(key=lambda pair: (-pair[1], pair[0]))
    return CapabilityAdoptionReport(
        total_tools=total,
        adoption=dict(sorted(adoption.items())),
        stacked_tools=tuple(stacked),
    )

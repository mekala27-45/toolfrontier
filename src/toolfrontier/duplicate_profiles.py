"""Duplicate capability profile report over a tool catalog.

Catalogs grow by accretion. Two tools with identical capability
profiles and near identical names split planner choices, double the
approval surface, and drift apart until one is the unsafe copy. This
report groups tools by scored capability set and risk level, names
groups with more than one tool, and flags name collisions after
normalizing case and separators.

Grouping uses declared capabilities only. Two tools in one group are
candidates for review, not proof either one is redundant, because
their implementations can differ where declarations do not.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .capability_risk import score_tool


@dataclass(frozen=True)
class ProfileGroup:
    """Tools sharing one capability profile and risk level."""

    capabilities: tuple[str, ...]
    level: str
    tools: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "capabilities": list(self.capabilities),
            "level": self.level,
            "tools": list(self.tools),
        }


@dataclass(frozen=True)
class DuplicateProfileReport:
    """Duplicate capability groups and normalized name collisions."""

    total_tools: int
    groups: tuple[ProfileGroup, ...] = field(default_factory=tuple)
    name_collisions: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def duplicated_tools(self) -> int:
        return sum(len(group.tools) for group in self.groups)

    def to_dict(self) -> dict:
        return {
            "total_tools": self.total_tools,
            "duplicate_groups": [group.to_dict() for group in self.groups],
            "duplicated_tools": self.duplicated_tools,
            "name_collisions": {k: list(v) for k, v in self.name_collisions.items()},
        }

    def to_markdown(self) -> str:
        lines = [
            "## Duplicate capability profiles",
            "",
            f"Tools: {self.total_tools}. Duplicate groups: {len(self.groups)}. "
            f"Name collisions: {len(self.name_collisions)}.",
            "",
        ]
        for group in self.groups:
            lines.append(f"- {group.level}: {', '.join(group.tools)}")
        return "\n".join(lines) + "\n"


def _normalized_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def duplicate_profile_report(
    catalog: Iterable[Mapping[str, Any]],
) -> DuplicateProfileReport:
    """Group catalog tools by capability profile and name collisions."""
    groups: dict[tuple[tuple[str, ...], str], list[str]] = {}
    names: dict[str, list[str]] = {}
    total = 0
    for tool in catalog:
        risk = score_tool(tool)
        total += 1
        key = (tuple(sorted(risk.capabilities)), risk.level)
        groups.setdefault(key, []).append(risk.name)
        names.setdefault(_normalized_name(risk.name), []).append(risk.name)
    duplicate_groups = tuple(sorted(
        (
            ProfileGroup(capabilities, level, tuple(sorted(tools)))
            for (capabilities, level), tools in groups.items()
            if len(tools) > 1
        ),
        key=lambda group: (-len(group.tools), group.tools),
    ))
    collisions = {
        normalized: tuple(sorted(originals))
        for normalized, originals in sorted(names.items())
        if len(set(originals)) > 1
    }
    return DuplicateProfileReport(total, duplicate_groups, collisions)

"""Alias report over catalog name aliases.

Aliases keep old tool names working after a rename. They also hide
which name callers actually use, and an alias pointing at a tool
that left the catalog fails only when called. This report checks
alias targets against the catalog, names dangling aliases, chains
where an alias points at another alias, and aliases shadowing a
real tool name.

The report reads the alias mapping as supplied. It does not resolve
which name a planner will pick.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class AliasReport:
    """Alias health shape against a catalog."""

    aliases: int
    dangling: tuple[str, ...] = ()
    chains: tuple[str, ...] = ()
    shadowing: tuple[str, ...] = ()
    targets: dict[str, int] = field(default_factory=dict)

    @property
    def healthy(self) -> bool:
        return not (self.dangling or self.chains or self.shadowing)

    def to_dict(self) -> dict:
        return {
            "aliases": self.aliases,
            "dangling": list(self.dangling),
            "chains": list(self.chains),
            "shadowing": list(self.shadowing),
            "targets": self.targets,
            "healthy": self.healthy,
        }

    def to_markdown(self) -> str:
        return (
            "## Tool aliases\n\n"
            f"Aliases: {self.aliases}. Dangling: {len(self.dangling)}. "
            f"Chains: {len(self.chains)}. Shadowing: {len(self.shadowing)}.\n"
        )


def alias_report(
    aliases: Mapping[str, str],
    catalog: Iterable[Mapping[str, Any] | str],
) -> AliasReport:
    """Check alias targets, chains, and shadowing against a catalog."""
    if not isinstance(aliases, Mapping):
        raise ValueError("aliases must be a mapping")
    tool_names: set[str] = set()
    for tool in catalog:
        if isinstance(tool, str):
            tool_names.add(tool)
        elif isinstance(tool, Mapping) and isinstance(tool.get("name"), str):
            tool_names.add(tool["name"])
    dangling: list[str] = []
    chains: list[str] = []
    shadowing: list[str] = []
    targets: dict[str, int] = {}
    for alias, target in aliases.items():
        if not isinstance(alias, str) or not isinstance(target, str):
            raise ValueError("aliases must map names to names")
        targets[target] = targets.get(target, 0) + 1
        if alias in tool_names:
            shadowing.append(alias)
        if target in aliases:
            chains.append(alias)
        elif target not in tool_names:
            dangling.append(alias)
    return AliasReport(
        aliases=len(aliases),
        dangling=tuple(sorted(dangling)),
        chains=tuple(sorted(chains)),
        shadowing=tuple(sorted(shadowing)),
        targets=dict(sorted(targets.items())),
    )

"""Catalog snapshots and drift between two tool catalogs.

A policy bundle records what was approved. It does not notice when the
catalog underneath it changes: a tool quietly gains a file write input,
a read only tool starts declaring destructive behavior, or a new shell
tool appears between reviews. A snapshot pins each tool name to its
capability risk score, level, capabilities, and a hash of its
definition. Diffing two snapshots names added, removed, and changed
tools, with risk movement called out separately because a score rise
is the change a reviewer must see first.

Snapshots are plain JSON with a digest over the canonical form, so the
same catalog hashes identically in any arrival order and a snapshot
file can be committed next to the policy bundle it was reviewed with.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .capability_risk import score_tool

SNAPSHOT_KIND = "toolfrontier-catalog-snapshot"
SNAPSHOT_SCHEMA_VERSION = 1


def _definition_hash(tool: Mapping[str, Any]) -> str:
    payload = json.dumps(tool, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SnapshotEntry:
    """One tool pinned by name, risk, and definition hash."""

    name: str
    risk_level: str
    risk_score: int
    capabilities: tuple[str, ...]
    definition_sha256: str

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "risk_level": self.risk_level,
            "risk_score": self.risk_score,
            "capabilities": list(self.capabilities),
            "definition_sha256": self.definition_sha256,
        }

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> SnapshotEntry:
        return cls(
            name=str(row["name"]),
            risk_level=str(row["risk_level"]),
            risk_score=int(row["risk_score"]),
            capabilities=tuple(str(c) for c in row.get("capabilities", [])),
            definition_sha256=str(row["definition_sha256"]),
        )


@dataclass(frozen=True)
class CatalogSnapshot:
    """Every tool in one catalog, sorted by name, with a digest."""

    entries: tuple[SnapshotEntry, ...]

    def by_name(self) -> dict[str, SnapshotEntry]:
        return {entry.name: entry for entry in self.entries}

    def digest(self) -> str:
        payload = json.dumps(
            [entry.to_dict() for entry in self.entries],
            sort_keys=True, separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return {
            "kind": SNAPSHOT_KIND,
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "tool_count": len(self.entries),
            "snapshot_sha256": self.digest(),
            "entries": [entry.to_dict() for entry in self.entries],
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> CatalogSnapshot:
        if not isinstance(payload, Mapping) or payload.get("kind") != SNAPSHOT_KIND:
            raise ValueError("snapshot kind does not match")
        if payload.get("schema_version") != SNAPSHOT_SCHEMA_VERSION:
            raise ValueError("snapshot schema version is not supported")
        rows = payload.get("entries")
        if not isinstance(rows, list):
            raise ValueError("snapshot entries must be a list")
        snapshot = cls(tuple(sorted(
            (SnapshotEntry.from_dict(row) for row in rows), key=lambda e: e.name
        )))
        names = [entry.name for entry in snapshot.entries]
        if len(names) != len(set(names)):
            raise ValueError("snapshot has duplicate tool names")
        recorded = payload.get("snapshot_sha256")
        if recorded is not None and recorded != snapshot.digest():
            raise ValueError("snapshot digest does not match its entries")
        return snapshot


def snapshot_catalog(tools: Iterable[Mapping[str, Any]]) -> CatalogSnapshot:
    """Pin a catalog of tool definition mappings into a snapshot."""
    entries: dict[str, SnapshotEntry] = {}
    for tool in tools:
        if not isinstance(tool, Mapping):
            raise ValueError("catalog tools must be mappings")
        risk = score_tool(tool)
        name = risk.name
        if name in entries:
            raise ValueError(f"duplicate tool name in catalog: {name}")
        entries[name] = SnapshotEntry(
            name=name,
            risk_level=risk.level,
            risk_score=risk.score,
            capabilities=tuple(sorted(risk.capabilities)),
            definition_sha256=_definition_hash(tool),
        )
    return CatalogSnapshot(tuple(entries[name] for name in sorted(entries)))


@dataclass(frozen=True)
class ToolChange:
    """One tool whose definition or risk moved between snapshots."""

    name: str
    before: SnapshotEntry
    after: SnapshotEntry

    @property
    def risk_delta(self) -> int:
        return self.after.risk_score - self.before.risk_score

    @property
    def gained_capabilities(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.after.capabilities) - set(self.before.capabilities)))

    @property
    def lost_capabilities(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.before.capabilities) - set(self.after.capabilities)))

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "risk_delta": self.risk_delta,
            "before_level": self.before.risk_level,
            "after_level": self.after.risk_level,
            "gained_capabilities": list(self.gained_capabilities),
            "lost_capabilities": list(self.lost_capabilities),
        }


@dataclass(frozen=True)
class SnapshotDiff:
    """Added, removed, and changed tools between two snapshots."""

    added: tuple[SnapshotEntry, ...]
    removed: tuple[SnapshotEntry, ...]
    changed: tuple[ToolChange, ...]
    unchanged: int

    @property
    def risk_increases(self) -> tuple[ToolChange, ...]:
        return tuple(change for change in self.changed if change.risk_delta > 0)

    @property
    def has_drift(self) -> bool:
        return bool(self.added or self.removed or self.changed)

    def to_dict(self) -> dict:
        return {
            "added": [entry.to_dict() for entry in self.added],
            "removed": [entry.to_dict() for entry in self.removed],
            "changed": [change.to_dict() for change in self.changed],
            "unchanged": self.unchanged,
            "risk_increase_count": len(self.risk_increases),
        }

    def to_markdown(self) -> str:
        lines = ["## Catalog drift", ""]
        lines.append(
            f"Added: {len(self.added)}. Removed: {len(self.removed)}. "
            f"Changed: {len(self.changed)}. Unchanged: {self.unchanged}."
        )
        for entry in self.added:
            lines.append(f"- added {entry.name} ({entry.risk_level}, score {entry.risk_score})")
        for entry in self.removed:
            lines.append(f"- removed {entry.name} ({entry.risk_level})")
        for change in self.changed:
            lines.append(
                f"- changed {change.name}: {change.before.risk_level} to "
                f"{change.after.risk_level}, risk delta {change.risk_delta:+d}"
            )
        return "\n".join(lines) + "\n"


def diff_snapshots(before: CatalogSnapshot, after: CatalogSnapshot) -> SnapshotDiff:
    """Compare two snapshots tool by tool."""
    old = before.by_name()
    new = after.by_name()
    added = tuple(new[name] for name in sorted(new.keys() - old.keys()))
    removed = tuple(old[name] for name in sorted(old.keys() - new.keys()))
    changed: list[ToolChange] = []
    unchanged = 0
    for name in sorted(old.keys() & new.keys()):
        if old[name].definition_sha256 == new[name].definition_sha256:
            unchanged += 1
        else:
            changed.append(ToolChange(name, old[name], new[name]))
    return SnapshotDiff(added, removed, tuple(changed), unchanged)

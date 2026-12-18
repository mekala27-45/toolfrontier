"""Approval policy bundles built from capability risk scores.

Scoring one tool at a time leaves a reviewer with a pile of verdicts and no
single artifact to approve, store, or compare against last week. A policy
bundle folds a whole tool list into three sorted lists, allow, approval
required, and deny, with the risk level, score, capabilities, and reasons
kept on every entry. The bundle carries a hash over its canonical form, so
two bundles with the same tools and the same rules hash identically no
matter what order the tools arrived in, and a diff between two bundles
names exactly which tools gained or lost an approval requirement.

The default rules are conservative. Critical tools are denied. High risk
and unknown tools need approval, and so does any tool carrying a shell,
credential, payment, delete, or file write capability, even when its total
score stays below the approval line. Everything else is allowed. Callers
can move capabilities or levels between the lists, but a critical tool in
the allow list is always a validation failure, including in a bundle that
was built by hand instead of through build_policy_bundle.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .capability_risk import CAPABILITIES, CapabilityRisk, score_tools

LEVELS = ("low", "medium", "high", "critical")
DECISIONS = ("allow", "approval_required", "deny")

DEFAULT_DENY_LEVELS = frozenset({"critical"})
DEFAULT_APPROVAL_LEVELS = frozenset({"high"})
DEFAULT_APPROVAL_CAPABILITIES = frozenset(
    {"shell_exec", "credential_access", "payment", "delete", "file_write"}
)
DEFAULT_DENY_CAPABILITIES: frozenset[str] = frozenset()


@dataclass(frozen=True)
class PolicyEntry:
    """One tool placed in a bundle, with the evidence behind the placement."""

    name: str
    decision: str
    level: str
    score: int
    capabilities: tuple[str, ...]
    reasons: tuple[str, ...]
    unknown: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "decision": self.decision,
            "level": self.level,
            "score": self.score,
            "capabilities": list(self.capabilities),
            "reasons": list(self.reasons),
            "unknown": self.unknown,
        }


@dataclass(frozen=True)
class PolicyBundle:
    """Allow, approval required, and deny lists for one tool catalog."""

    entries: tuple[PolicyEntry, ...]
    bundle_hash: str
    deny_levels: tuple[str, ...] = tuple(sorted(DEFAULT_DENY_LEVELS))
    approval_levels: tuple[str, ...] = tuple(sorted(DEFAULT_APPROVAL_LEVELS))
    deny_capabilities: tuple[str, ...] = ()
    approval_capabilities: tuple[str, ...] = tuple(sorted(DEFAULT_APPROVAL_CAPABILITIES))

    def _names(self, decision: str) -> tuple[str, ...]:
        return tuple(entry.name for entry in self.entries if entry.decision == decision)

    @property
    def allow(self) -> tuple[str, ...]:
        return self._names("allow")

    @property
    def approval_required(self) -> tuple[str, ...]:
        return self._names("approval_required")

    @property
    def deny(self) -> tuple[str, ...]:
        return self._names("deny")

    @property
    def counts(self) -> dict[str, int]:
        return {decision: len(self._names(decision)) for decision in DECISIONS}

    def decision_for(self, name: str) -> str | None:
        for entry in self.entries:
            if entry.name == name:
                return entry.decision
        return None

    def entry_for(self, name: str) -> PolicyEntry | None:
        for entry in self.entries:
            if entry.name == name:
                return entry
        return None

    def as_dict(self) -> dict[str, Any]:
        return {
            "bundle_hash": self.bundle_hash,
            "allow": list(self.allow),
            "approval_required": list(self.approval_required),
            "deny": list(self.deny),
            "counts": self.counts,
            "rules": {
                "deny_levels": list(self.deny_levels),
                "approval_levels": list(self.approval_levels),
                "deny_capabilities": list(self.deny_capabilities),
                "approval_capabilities": list(self.approval_capabilities),
            },
            "entries": [entry.as_dict() for entry in self.entries],
        }

    def render(self) -> str:
        lines = [f"bundle: {self.bundle_hash}"]
        for decision in DECISIONS:
            names = self._names(decision)
            lines.append(f"{decision}: {len(names)} {', '.join(names) if names else 'none'}")
        return "\n".join(lines)


@dataclass(frozen=True)
class PolicyDiff:
    """What changed between two bundles, approval movement first."""

    added_approvals: tuple[str, ...]
    removed_approvals: tuple[str, ...]
    added_allow: tuple[str, ...]
    removed_allow: tuple[str, ...]
    added_deny: tuple[str, ...]
    removed_deny: tuple[str, ...]
    moved: tuple[tuple[str, str, str], ...]
    added_tools: tuple[str, ...]
    removed_tools: tuple[str, ...]
    hash_changed: bool

    @property
    def changed(self) -> bool:
        return bool(self.moved or self.added_tools or self.removed_tools)

    def as_dict(self) -> dict[str, Any]:
        return {
            "added_approvals": list(self.added_approvals),
            "removed_approvals": list(self.removed_approvals),
            "added_allow": list(self.added_allow),
            "removed_allow": list(self.removed_allow),
            "added_deny": list(self.added_deny),
            "removed_deny": list(self.removed_deny),
            "moved": [
                {"name": name, "from": old, "to": new} for name, old, new in self.moved
            ],
            "added_tools": list(self.added_tools),
            "removed_tools": list(self.removed_tools),
            "hash_changed": self.hash_changed,
            "changed": self.changed,
        }


def _checked(values: Iterable[str], allowed: tuple[str, ...], label: str) -> frozenset[str]:
    chosen = frozenset(values)
    bad = sorted(chosen - set(allowed))
    if bad:
        raise ValueError(f"unknown {label}: {', '.join(bad)}")
    return chosen


def _decide(
    risk: CapabilityRisk,
    deny_levels: frozenset[str],
    approval_levels: frozenset[str],
    deny_capabilities: frozenset[str],
    approval_capabilities: frozenset[str],
) -> str:
    capabilities = set(risk.capabilities)
    if risk.level in deny_levels or capabilities & deny_capabilities:
        return "deny"
    if (
        risk.level in approval_levels
        or risk.unknown
        or risk.requires_approval
        or capabilities & approval_capabilities
    ):
        return "approval_required"
    return "allow"


def _bundle_hash(entries: tuple[PolicyEntry, ...], rules: dict[str, list[str]]) -> str:
    canonical = json.dumps(
        {"entries": [entry.as_dict() for entry in entries], "rules": rules},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_policy_bundle(
    tools: Iterable[Mapping[str, Any]],
    *,
    deny_levels: Iterable[str] = DEFAULT_DENY_LEVELS,
    approval_levels: Iterable[str] = DEFAULT_APPROVAL_LEVELS,
    deny_capabilities: Iterable[str] = DEFAULT_DENY_CAPABILITIES,
    approval_capabilities: Iterable[str] = DEFAULT_APPROVAL_CAPABILITIES,
) -> PolicyBundle:
    """Score a tool list and place every tool in allow, approval, or deny.

    Entries sort by name, so the bundle and its hash do not depend on the
    order tools were listed in. Duplicate tool names are rejected, since a
    bundle with two verdicts for one name cannot be enforced.
    """
    deny_level_set = _checked(deny_levels, LEVELS, "deny level")
    approval_level_set = _checked(approval_levels, LEVELS, "approval level")
    deny_capability_set = _checked(deny_capabilities, CAPABILITIES, "deny capability")
    approval_capability_set = _checked(
        approval_capabilities, CAPABILITIES, "approval capability"
    )

    risks = score_tools(tools)
    names = [risk.name for risk in risks]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"duplicate tool names: {', '.join(duplicates)}")

    entries = tuple(
        sorted(
            (
                PolicyEntry(
                    name=risk.name,
                    decision=_decide(
                        risk,
                        deny_level_set,
                        approval_level_set,
                        deny_capability_set,
                        approval_capability_set,
                    ),
                    level=risk.level,
                    score=risk.score,
                    capabilities=risk.capabilities,
                    reasons=risk.reasons,
                    unknown=risk.unknown,
                )
                for risk in risks
            ),
            key=lambda entry: entry.name,
        )
    )
    rules = {
        "deny_levels": sorted(deny_level_set),
        "approval_levels": sorted(approval_level_set),
        "deny_capabilities": sorted(deny_capability_set),
        "approval_capabilities": sorted(approval_capability_set),
    }
    bundle = PolicyBundle(
        entries=entries,
        bundle_hash=_bundle_hash(entries, rules),
        deny_levels=tuple(rules["deny_levels"]),
        approval_levels=tuple(rules["approval_levels"]),
        deny_capabilities=tuple(rules["deny_capabilities"]),
        approval_capabilities=tuple(rules["approval_capabilities"]),
    )
    validate_policy_bundle(bundle)
    return bundle


def critical_in_allow(bundle: PolicyBundle) -> tuple[str, ...]:
    """Names of critical tools sitting in the allow list. Must be empty."""
    return tuple(
        entry.name
        for entry in bundle.entries
        if entry.decision == "allow" and entry.level == "critical"
    )


def validate_policy_bundle(bundle: PolicyBundle) -> None:
    """Raise when a bundle cannot be enforced as written.

    Checks the invariant that matters most, no critical tool in allow, plus
    duplicate names and decisions or levels outside the known sets. This
    runs on every built bundle and can be run again on a bundle loaded
    from storage before it is enforced.
    """
    names = [entry.name for entry in bundle.entries]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"duplicate tool names: {', '.join(duplicates)}")
    for entry in bundle.entries:
        if entry.decision not in DECISIONS:
            raise ValueError(f"unknown decision for {entry.name}: {entry.decision}")
        if entry.level not in LEVELS:
            raise ValueError(f"unknown level for {entry.name}: {entry.level}")
    offenders = critical_in_allow(bundle)
    if offenders:
        raise ValueError(f"critical tools must not be allowed: {', '.join(offenders)}")


def diff_policy_bundles(old: PolicyBundle, new: PolicyBundle) -> PolicyDiff:
    """Compare two bundles. Added approvals are tools newly needing approval."""
    old_decisions = {entry.name: entry.decision for entry in old.entries}
    new_decisions = {entry.name: entry.decision for entry in new.entries}
    common = sorted(set(old_decisions) & set(new_decisions))

    def gained(decision: str) -> tuple[str, ...]:
        return tuple(
            name
            for name in sorted(new_decisions)
            if new_decisions[name] == decision and old_decisions.get(name) != decision
        )

    def lost(decision: str) -> tuple[str, ...]:
        return tuple(
            name
            for name in sorted(old_decisions)
            if old_decisions[name] == decision and new_decisions.get(name) != decision
        )

    return PolicyDiff(
        added_approvals=gained("approval_required"),
        removed_approvals=lost("approval_required"),
        added_allow=gained("allow"),
        removed_allow=lost("allow"),
        added_deny=gained("deny"),
        removed_deny=lost("deny"),
        moved=tuple(
            (name, old_decisions[name], new_decisions[name])
            for name in common
            if old_decisions[name] != new_decisions[name]
        ),
        added_tools=tuple(sorted(set(new_decisions) - set(old_decisions))),
        removed_tools=tuple(sorted(set(old_decisions) - set(new_decisions))),
        hash_changed=old.bundle_hash != new.bundle_hash,
    )

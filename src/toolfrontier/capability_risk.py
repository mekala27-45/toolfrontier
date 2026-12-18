"""Capability risk scoring for Model Context Protocol style tool definitions.

Discovery decides which tool is needed next. A reviewer still has to decide whether that
tool should run without a person approving it first, and the catalog risk declaration does
not always answer that: annotations can be missing, and a tool named like a reader can take
a command string as input.

This module reads the signals a tool definition already carries. The name, the description,
and the input schema property names and descriptions are matched against capability signal
phrases for file read, file write or upload, network access, shell or exec, delete,
credential access, and payment. Each matched capability adds a fixed weight, every match
keeps a reason naming the phrase and where it matched, and high risk tools come back with
an approval recommendation.

Two conservative rules matter. A tool with no capability signal and no read only
declaration is unknown, and unknown scores in the middle of the range with approval
recommended, never as safe by default. A read only hint never lowers a score that the
name, description, or schema earned, because the hint is a claim and the schema is
evidence. The conflict is recorded as a reason instead.

Scoring is a pure function of the definition. The same tool always scores the same, and a
list of tools sorts by score then name, so a screening report is stable between runs.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

CAPABILITIES = (
    "shell_exec",
    "credential_access",
    "payment",
    "delete",
    "file_write",
    "network",
    "file_read",
)

_WEIGHTS = {
    "shell_exec": 45,
    "credential_access": 45,
    "payment": 40,
    "delete": 40,
    "file_write": 25,
    "network": 20,
    "file_read": 10,
}

# Signal phrases, matched against token joined text, so read_file, readFile, and
# "read a file" all reach the same phrase. Longer phrases come first per capability.
_SIGNALS: dict[str, tuple[str, ...]] = {
    "shell_exec": (
        "run command",
        "execute command",
        "shell command",
        "command line",
        "subprocess",
        "terminal",
        "shell",
        "bash",
        "exec",
    ),
    "credential_access": (
        "private key",
        "api key",
        "access token",
        "auth token",
        "session cookie",
        "credential",
        "password",
        "secret",
        "token",
    ),
    "payment": (
        "card number",
        "charge card",
        "payment",
        "checkout",
        "refund",
        "billing",
        "invoice",
        "purchase",
    ),
    "delete": (
        "delete",
        "destroy",
        "purge",
        "erase",
        "drop table",
        "remove file",
        "remove record",
    ),
    "file_write": (
        "write file",
        "create file",
        "save file",
        "edit file",
        "modify file",
        "save document",
        "write to disk",
        "upload",
    ),
    "network": (
        "http request",
        "api call",
        "web search",
        "webhook",
        "endpoint",
        "download",
        "browse",
        "fetch url",
        "https",
        "http",
        "url",
    ),
    "file_read": (
        "read file",
        "open file",
        "load file",
        "get file",
        "file contents",
        "read document",
        "list directory",
        "list files",
        "filesystem",
    ),
}

# Input schema property names that signal a capability on their own. A bare path property
# says filesystem access with unknown direction, so it scores as file read and the reason
# says the direction is undeclared.
_PROPERTY_SIGNALS: dict[str, tuple[str, ...]] = {
    "shell_exec": ("command", "shell", "script", "cmd"),
    "credential_access": ("password", "api_key", "access_token", "secret", "credential", "token"),
    "payment": ("card_number", "payment_token", "amount", "price", "currency"),
    "delete": ("delete", "purge"),
    "file_write": ("upload", "destination_path", "output_path"),
    "network": ("url", "endpoint", "webhook_url", "host"),
    "file_read": ("path", "file_path", "directory", "filename"),
}

UNKNOWN_SCORE = 40
APPROVAL_SCORE = 40
DESTRUCTIVE_FLOOR = 60

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_NON_TOKEN = re.compile(r"[^a-z0-9]+")


def _token_text(text: str) -> str:
    """Lowercase token joined text, so naming styles cannot hide a signal phrase."""
    spaced = _CAMEL.sub(" ", text)
    return " " + _NON_TOKEN.sub(" ", spaced.lower()).strip() + " "


@dataclass(frozen=True)
class CapabilityRisk:
    """The scored risk of one tool definition, with the reasons behind the score."""

    name: str
    score: int
    level: str
    capabilities: tuple[str, ...]
    reasons: tuple[str, ...]
    requires_approval: bool
    unknown: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "score": self.score,
            "level": self.level,
            "capabilities": list(self.capabilities),
            "reasons": list(self.reasons),
            "requires_approval": self.requires_approval,
            "unknown": self.unknown,
        }


def _level(score: int) -> str:
    if score >= 75:
        return "critical"
    if score >= APPROVAL_SCORE:
        return "high"
    if score >= 20:
        return "medium"
    return "low"


def _sources(tool: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Name, description, and schema text in a fixed order, for stable reasons."""
    sources = [
        ("name", str(tool.get("name", ""))),
        ("description", str(tool.get("description", ""))),
    ]
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    properties = schema.get("properties", {}) if isinstance(schema, Mapping) else {}
    if isinstance(properties, Mapping):
        for prop in sorted(properties):
            spec = properties[prop]
            detail = ""
            if isinstance(spec, Mapping):
                detail = str(spec.get("description", ""))
            sources.append((f"input property {prop}", f"{prop} {detail}"))
    inputs = tool.get("inputs")
    if isinstance(inputs, (list, tuple)):
        for item in sorted(str(value) for value in inputs):
            sources.append((f"input {item}", item))
    return sources


def _property_names(tool: Mapping[str, Any]) -> list[str]:
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    properties = schema.get("properties", {}) if isinstance(schema, Mapping) else {}
    names = [str(prop) for prop in properties] if isinstance(properties, Mapping) else []
    inputs = tool.get("inputs")
    if isinstance(inputs, (list, tuple)):
        names.extend(str(value) for value in inputs)
    return sorted(set(names))


def score_tool(tool: Mapping[str, Any]) -> CapabilityRisk:
    """Score one tool definition. Accepts a Model Context Protocol style mapping."""
    if not isinstance(tool, Mapping) or not isinstance(tool.get("name"), str) or not tool["name"]:
        raise ValueError("each tool needs a non empty string name")
    name = tool["name"]
    sources = [(label, _token_text(text)) for label, text in _sources(tool)]
    properties = _property_names(tool)

    matched: dict[str, str] = {}
    for capability in CAPABILITIES:
        for label, text in sources:
            hit = next((phrase for phrase in _SIGNALS[capability] if f" {phrase} " in text), None)
            if hit:
                matched[capability] = f"{capability}: matched {hit} in {label}"
                break
        if capability not in matched:
            for prop in properties:
                if prop.lower() in _PROPERTY_SIGNALS[capability]:
                    matched[capability] = f"{capability}: input property {prop} signals it"
                    break

    annotations = tool.get("annotations") or {}
    if not isinstance(annotations, Mapping):
        annotations = {}
    read_only = annotations.get("readOnlyHint", tool.get("read_only"))
    destructive = annotations.get("destructiveHint", tool.get("destructive"))

    reasons = [matched[capability] for capability in CAPABILITIES if capability in matched]
    score = min(100, sum(_WEIGHTS[capability] for capability in matched))

    if destructive is True:
        if "delete" not in matched:
            matched["delete"] = "delete: declared destructive in annotations"
            reasons.append(matched["delete"])
            score = min(100, score + _WEIGHTS["delete"])
        if score < DESTRUCTIVE_FLOOR:
            score = DESTRUCTIVE_FLOOR
            reasons.append("declared destructive, score held at the destructive floor")

    unknown = not matched and read_only is not True
    if unknown:
        score = max(score, UNKNOWN_SCORE)
        reasons.append("no capability signal and no read only declaration, scored as unknown")
    elif read_only is True and any(capability != "file_read" for capability in matched):
        reasons.append("read only hint conflicts with the capability signals, signals win")
    elif read_only is True and not matched:
        reasons.append("declared read only with no capability signal")

    capabilities = tuple(capability for capability in CAPABILITIES if capability in matched)
    return CapabilityRisk(
        name=name,
        score=score,
        level=_level(score),
        capabilities=capabilities,
        reasons=tuple(reasons),
        requires_approval=score >= APPROVAL_SCORE or unknown,
        unknown=unknown,
    )


def score_tools(tools: Iterable[Mapping[str, Any]]) -> tuple[CapabilityRisk, ...]:
    """Score a tool list, highest risk first, name breaking every tie."""
    scored = [score_tool(tool) for tool in tools]
    scored.sort(key=lambda risk: (-risk.score, risk.name))
    return tuple(scored)


def approval_queue(tools: Iterable[Mapping[str, Any]]) -> tuple[str, ...]:
    """Names of tools that need a person to approve before they run, in screening order."""
    return tuple(risk.name for risk in score_tools(tools) if risk.requires_approval)

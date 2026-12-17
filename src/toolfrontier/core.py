"""Execution grounded tool discovery over a typed tool catalog.

Relevance retrieval ranks tools by how closely their descriptions match the
task text. That fails when the tool needed next supplies a prerequisite that
the task never mentions. toolfrontier derives the next target backward from
the goal instead: at any point the frontier is the set of typed inputs that
are still unmet on some path to the goal, and discovery retrieves a provider
for a frontier item before it retrieves anything else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


@dataclass(frozen=True)
class Tool:
    name: str
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    description: str = ""
    cost: float = 1.0

    @classmethod
    def from_dict(cls, raw: dict) -> Tool:
        if not isinstance(raw, dict) or not isinstance(raw.get("name"), str) or not raw["name"]:
            raise ValueError("each tool needs a non empty string name")
        for key in ("inputs", "outputs"):
            value = raw.get(key, [])
            if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
                raise ValueError(f"tool {raw['name']} {key} must be a list of non empty strings")
        cost = raw.get("cost", 1.0)
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or cost <= 0:
            raise ValueError(f"tool {raw['name']} cost must be a positive number")
        return cls(
            name=raw["name"],
            inputs=tuple(dict.fromkeys(raw.get("inputs", []))),
            outputs=tuple(dict.fromkeys(raw.get("outputs", []))),
            description=str(raw.get("description", "")),
            cost=float(cost),
        )


class Catalog:
    def __init__(self, tools: list[Tool], aliases: dict[str, str] | None = None) -> None:
        self.aliases = dict(aliases or {})
        for alias, canonical in self.aliases.items():
            if not alias or not canonical or alias == canonical:
                raise ValueError("aliases must map a name to a different canonical name")
            if canonical in self.aliases:
                raise ValueError("alias chains are not allowed, map straight to the canonical name")
        tools = [
            Tool(
                name=t.name,
                inputs=tuple(dict.fromkeys(self.canonical(i) for i in t.inputs)),
                outputs=tuple(dict.fromkeys(self.canonical(o) for o in t.outputs)),
                description=t.description,
                cost=t.cost,
            )
            for t in tools
        ]
        names = [t.name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("tool names must be unique")
        self.tools = tuple(tools)
        self.by_name = {t.name: t for t in tools}
        self.providers: dict[str, list[Tool]] = {}
        for tool in tools:
            for output in tool.outputs:
                self.providers.setdefault(output, []).append(tool)
        for providers in self.providers.values():
            providers.sort(key=lambda t: (len(t.inputs), t.cost, t.name))

    def canonical(self, item: str) -> str:
        return self.aliases.get(item, item)

    @classmethod
    def from_dict(cls, raw: dict) -> Catalog:
        if not isinstance(raw, dict) or not isinstance(raw.get("tools"), list) or not raw["tools"]:
            raise ValueError("catalog needs a non empty tools list")
        aliases = raw.get("aliases", {})
        if not isinstance(aliases, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in aliases.items()
        ):
            raise ValueError("aliases must map string names to string canonical names")
        return cls([Tool.from_dict(t) for t in raw["tools"]], aliases=aliases)

    @classmethod
    def from_mcp_tools(cls, raw_tools: list[dict], aliases: dict[str, str] | None = None) -> Catalog:
        """Import a Model Context Protocol style tool list.

        Required input schema properties become typed inputs. Output schema
        properties become typed outputs. A tool with no output schema
        provides a single item named after the tool result, so it can still
        sit on a frontier instead of vanishing from the graph.
        """
        if not isinstance(raw_tools, list) or not raw_tools:
            raise ValueError("a non empty tool list is required")
        tools = []
        for raw in raw_tools:
            if not isinstance(raw, dict) or not isinstance(raw.get("name"), str) or not raw["name"]:
                raise ValueError("each tool needs a non empty string name")
            schema = raw.get("inputSchema") or {}
            required = schema.get("required", []) if isinstance(schema, dict) else []
            if not isinstance(required, list) or not all(isinstance(v, str) and v for v in required):
                raise ValueError(f"tool {raw['name']} required inputs must be non empty strings")
            out_schema = raw.get("outputSchema") or {}
            properties = out_schema.get("properties", {}) if isinstance(out_schema, dict) else {}
            outputs = list(properties) if isinstance(properties, dict) and properties else [f"{raw['name']}_result"]
            tools.append(
                Tool(
                    name=raw["name"],
                    inputs=tuple(required),
                    outputs=tuple(outputs),
                    description=str(raw.get("description", "")),
                )
            )
        return cls(tools, aliases=aliases)

    def provider_for(self, item: str, available: set[str]) -> Tool | None:
        """Cheapest provider by unmet input count, then cost, then name."""
        candidates = self.providers.get(item, [])
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda t: (len([i for i in t.inputs if i not in available]), t.cost, t.name),
        )


@dataclass
class Plan:
    steps: list[str] = field(default_factory=list)
    frontier: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    total_cost: float = 0.0

    @property
    def complete(self) -> bool:
        return not self.unresolved


def plan(catalog: Catalog, goal: list[str], available: list[str] | None = None) -> Plan:
    """Backward chain from the goal to an ordered, executable step list.

    The frontier reported is the set of leaf inputs that no tool provides and
    the caller does not already hold, plus any goal item with no provider.
    Cycles are detected on the current resolution stack and reported as
    unresolved instead of looping.
    """
    have = {catalog.canonical(i) for i in (available or [])}
    goal = [catalog.canonical(g) for g in goal]
    result = Plan()
    planned: set[str] = set()

    def resolve(item: str, stack: tuple[str, ...]) -> bool:
        if item in have:
            return True
        if item in stack:
            if item not in result.unresolved:
                result.unresolved.append(item)
            return False
        tool = catalog.provider_for(item, have)
        if tool is None:
            if item not in result.frontier:
                result.frontier.append(item)
            if item not in result.unresolved:
                result.unresolved.append(item)
            return False
        ok = True
        for need in tool.inputs:
            if not resolve(need, stack + (item,)):
                ok = False
        if ok and tool.name not in planned:
            planned.add(tool.name)
            result.steps.append(tool.name)
            result.total_cost += tool.cost
            have.update(tool.outputs)
        return ok

    for item in goal:
        resolve(item, ())
    result.frontier.sort()
    result.unresolved = [i for i in result.unresolved if i not in have]
    return result


@dataclass
class Discovery:
    policy: str
    completed: bool
    retrievals: list[str] = field(default_factory=list)
    executed: list[str] = field(default_factory=list)
    on_frontier: int = 0
    wasted: int = 0
    frontier: list[str] = field(default_factory=list)

    @property
    def on_frontier_rate(self) -> float:
        return self.on_frontier / len(self.retrievals) if self.retrievals else 0.0


def _frontier_items(catalog: Catalog, goal: list[str], have: set[str]) -> set[str]:
    """Unmet typed items on some backward path from the goal."""
    frontier: set[str] = set()
    seen: set[str] = set()

    def walk(item: str) -> None:
        if item in have or item in seen:
            return
        seen.add(item)
        frontier.add(item)
        tool = catalog.provider_for(item, have)
        if tool is not None:
            for need in tool.inputs:
                if need not in have:
                    walk(need)

    for item in goal:
        walk(item)
    return frontier


def discover(
    catalog: Catalog,
    task: str,
    goal: list[str],
    available: list[str] | None = None,
    cap: int = 20,
    policy: str = "frontier",
) -> Discovery:
    """Simulate capped tool discovery under one target selection policy.

    Both policies share the same executor: a retrieved tool runs as soon as
    its inputs are held, and execution repeats until nothing new runs. They
    differ only in which tool is retrieved next. The relevance policy ranks
    by description overlap with the task. The frontier policy retrieves a
    provider for an unmet prerequisite, deepest first.
    """
    if policy not in ("frontier", "relevance"):
        raise ValueError("policy must be frontier or relevance")
    if cap < 1:
        raise ValueError("cap must be at least 1")
    have = {catalog.canonical(i) for i in (available or [])}
    goal = [catalog.canonical(g) for g in goal]
    held: list[Tool] = []
    result = Discovery(policy=policy, completed=False)
    task_tokens = _tokens(task)

    def relevance(tool: Tool) -> tuple[int, str]:
        overlap = len(task_tokens & _tokens(tool.name + " " + tool.description))
        return (-overlap, tool.name)

    while len(result.retrievals) < cap and not all(g in have for g in goal):
        frontier = _frontier_items(catalog, goal, have)
        if policy == "frontier":
            # Deepest frontier item first: one whose provider needs nothing
            # unmet, so execution can actually advance this round.
            ordered = sorted(
                frontier,
                key=lambda item: (
                    0
                    if catalog.provider_for(item, have) is not None
                    and all(i in have for i in catalog.provider_for(item, have).inputs)  # type: ignore[union-attr]
                    else 1,
                    item,
                ),
            )
            nxt = None
            for item in ordered:
                tool = catalog.provider_for(item, have)
                if tool is not None and tool.name not in result.retrievals:
                    nxt = tool
                    break
            if nxt is None:
                break
        else:
            remaining = [t for t in catalog.tools if t.name not in result.retrievals]
            if not remaining:
                break
            nxt = min(remaining, key=relevance)
        result.retrievals.append(nxt.name)
        if frontier & set(nxt.outputs):
            result.on_frontier += 1
        else:
            result.wasted += 1
        held.append(nxt)
        progressed = True
        while progressed:
            progressed = False
            for tool in held:
                if tool.name in result.executed:
                    continue
                if all(i in have for i in tool.inputs):
                    result.executed.append(tool.name)
                    have.update(tool.outputs)
                    progressed = True
    result.completed = all(g in have for g in goal)
    result.frontier = sorted(_frontier_items(catalog, goal, have))
    return result


def evaluate(cases: list[dict]) -> dict:
    """Run both policies over identical cases and aggregate the gap."""
    if not cases:
        raise ValueError("at least one case is required")
    summary: dict[str, dict] = {}
    for policy in ("relevance", "frontier"):
        runs = []
        for case in cases:
            catalog = Catalog.from_dict(case["catalog"])
            runs.append(
                discover(
                    catalog,
                    case.get("task", ""),
                    case["goal"],
                    case.get("available", []),
                    cap=int(case.get("cap", 20)),
                    policy=policy,
                )
            )
        summary[policy] = {
            "cases": len(runs),
            "completed": sum(1 for r in runs if r.completed),
            "completion_rate": round(sum(1 for r in runs if r.completed) / len(runs), 3),
            "mean_retrievals": round(sum(len(r.retrievals) for r in runs) / len(runs), 3),
            "mean_on_frontier_rate": round(
                sum(r.on_frontier_rate for r in runs) / len(runs), 3
            ),
            "mean_wasted": round(sum(r.wasted for r in runs) / len(runs), 3),
        }
    return summary

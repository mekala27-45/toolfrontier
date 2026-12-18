"""Execution grounded tool discovery over a typed tool catalog.

Relevance retrieval ranks tools by how closely their descriptions match the
task text. That fails when the tool needed next supplies a prerequisite that
the task never mentions. toolfrontier derives the next target backward from
the goal instead: at any point the frontier is the set of typed inputs that
are still unmet on some path to the goal, and discovery retrieves a provider
for a frontier item before it retrieves anything else.
"""

from __future__ import annotations

import base64
import json
import math
import re
from dataclasses import dataclass, field
from fractions import Fraction

_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


RISKS = ("destructive", "unknown", "write", "read")
_RISK_RANK = {risk: rank for rank, risk in enumerate(RISKS)}


@dataclass(frozen=True)
class Tool:
    name: str
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    description: str = ""
    cost: float = 1.0
    read_only: bool | None = None
    destructive: bool | None = None

    @property
    def risk(self) -> str:
        """Access risk for screening. Undeclared is unknown, never read.

        A destructive declaration wins over a read only declaration, so a
        contradictory catalog entry is screened at the higher risk.
        """
        if self.destructive:
            return "destructive"
        if self.read_only is True:
            return "read"
        if self.read_only is False:
            return "write"
        return "unknown"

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
        for key in ("read_only", "destructive"):
            if key in raw and not isinstance(raw[key], bool):
                raise ValueError(f"tool {raw['name']} {key} must be a boolean")
        return cls(
            name=raw["name"],
            inputs=tuple(dict.fromkeys(raw.get("inputs", []))),
            outputs=tuple(dict.fromkeys(raw.get("outputs", []))),
            description=str(raw.get("description", "")),
            cost=float(cost),
            read_only=raw.get("read_only"),
            destructive=raw.get("destructive"),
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
                read_only=t.read_only,
                destructive=t.destructive,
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
            annotations = raw.get("annotations") or {}
            if not isinstance(annotations, dict):
                raise ValueError(f"tool {raw['name']} annotations must be an object")
            hints = {}
            for hint, key in (("readOnlyHint", "read_only"), ("destructiveHint", "destructive")):
                if hint in annotations and not isinstance(annotations[hint], bool):
                    raise ValueError(f"tool {raw['name']} {hint} must be a boolean")
                hints[key] = annotations.get(hint)
            tools.append(
                Tool(
                    name=raw["name"],
                    inputs=tuple(required),
                    outputs=tuple(outputs),
                    description=str(raw.get("description", "")),
                    read_only=hints["read_only"],
                    destructive=hints["destructive"],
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


@dataclass(frozen=True)
class CatalogPage:
    tools: tuple[Tool, ...]
    total: int
    next_cursor: str | None = None

    @property
    def names(self) -> list[str]:
        return [t.name for t in self.tools]


_SORTS = ("name", "risk", "cost", "inputs")


def _sort_key(sort: str):
    if sort == "risk":
        return lambda t: (_RISK_RANK[t.risk], t.name)
    if sort == "cost":
        return lambda t: (t.cost, t.name)
    if sort == "inputs":
        return lambda t: (len(t.inputs), t.name)
    return lambda t: (t.name,)


def _encode_cursor(sort: str, risk: str | None, requires: tuple[str, ...], after: str) -> str:
    payload = {"v": 1, "sort": sort, "risk": risk, "requires": list(requires), "after": after}
    return base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()


def _decode_cursor(cursor: str, sort: str, risk: str | None, requires: tuple[str, ...]) -> str:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("invalid pagination cursor") from exc
    if not isinstance(payload, dict) or payload.get("v") != 1 or not isinstance(payload.get("after"), str):
        raise ValueError("invalid pagination cursor")
    if payload.get("sort") != sort or payload.get("risk") != risk or payload.get("requires") != list(requires):
        raise ValueError("pagination cursor does not match this listing")
    return payload["after"]


def list_tools(
    catalog: Catalog,
    *,
    risk: str | None = None,
    requires: str | list[str] | tuple[str, ...] | None = None,
    sort: str = "name",
    limit: int = 20,
    cursor: str | None = None,
) -> CatalogPage:
    """List catalog tools for triage, deterministically.

    Filters combine: ``risk`` is one of destructive, unknown, write, read,
    and ``requires`` names typed inputs every listed tool must declare
    (aliases are canonicalized). Sort is stable with name as the final key
    in every order; risk sort puts destructive first and read last, which
    is the order a reviewer screens a gateway catalog in. ``cursor`` is the
    opaque ``next_cursor`` from the previous page of the same listing; a
    cursor from a different filter or sort is rejected instead of silently
    paging the wrong set.
    """
    if risk is not None and risk not in RISKS:
        raise ValueError(f"risk must be one of {', '.join(RISKS)}")
    if sort not in _SORTS:
        raise ValueError(f"sort must be one of {', '.join(_SORTS)}")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    if requires is None:
        wanted: tuple[str, ...] = ()
    elif isinstance(requires, str):
        wanted = (catalog.canonical(requires),)
    else:
        wanted = tuple(sorted({catalog.canonical(r) for r in requires}))
    if any(not r for r in wanted):
        raise ValueError("requires must name non empty typed inputs")
    matched = sorted(
        (
            t
            for t in catalog.tools
            if (risk is None or t.risk == risk) and set(wanted) <= set(t.inputs)
        ),
        key=_sort_key(sort),
    )
    start = 0
    if cursor is not None:
        after = _decode_cursor(cursor, sort, risk, wanted)
        names = [t.name for t in matched]
        if after not in names:
            raise ValueError("pagination cursor does not match this listing")
        start = names.index(after) + 1
    page = tuple(matched[start : start + limit])
    next_cursor = (
        _encode_cursor(sort, risk, wanted, page[-1].name)
        if page and start + limit < len(matched)
        else None
    )
    return CatalogPage(tools=page, total=len(matched), next_cursor=next_cursor)


@dataclass(frozen=True)
class TriageReport:
    total: int
    counts: dict[str, int]
    groups: dict[str, list[str]]
    needs_review: list[str]

    def as_dict(self) -> dict:
        return {
            "total": self.total,
            "counts": dict(self.counts),
            "groups": {risk: list(names) for risk, names in self.groups.items()},
            "needs_review": list(self.needs_review),
        }


def triage_report(catalog: Catalog) -> TriageReport:
    """Group every tool by access risk, highest risk first.

    Counts cover all four risk classes even when a class is empty, so a
    report diff between two catalog versions shows a class appearing or
    clearing. ``needs_review`` is the destructive and unknown tools in
    screening order: undeclared tools are listed for review, never assumed
    read only.
    """
    groups = {
        risk: sorted(t.name for t in catalog.tools if t.risk == risk) for risk in RISKS
    }
    return TriageReport(
        total=len(catalog.tools),
        counts={risk: len(names) for risk, names in groups.items()},
        groups=groups,
        needs_review=groups["destructive"] + groups["unknown"],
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


@dataclass(frozen=True)
class _Decision:
    """Provider choice recorded at the moment the planner made it.

    ``have`` is the holdings snapshot at selection time, which includes
    outputs of subtrees planned earlier in the same run. Alternative
    providers are judged against that snapshot, not against the initial
    holdings, so the stated reason matches the choice that was made.
    """

    item: str
    have: frozenset[str]


def _run_plan(
    catalog: Catalog, goal: list[str], have: set[str]
) -> tuple[Plan, dict[str, _Decision]]:
    result = Plan()
    planned: set[str] = set()
    decisions: dict[str, _Decision] = {}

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
        decision = _Decision(item=item, have=frozenset(have))
        ok = True
        for need in tool.inputs:
            if not resolve(need, stack + (item,)):
                ok = False
        if ok and tool.name not in planned:
            planned.add(tool.name)
            decisions[tool.name] = decision
            result.steps.append(tool.name)
            result.total_cost += tool.cost
            have.update(tool.outputs)
        return ok

    for item in goal:
        resolve(item, ())
    result.frontier.sort()
    result.unresolved = [i for i in result.unresolved if i not in have]
    return result, decisions


def plan(catalog: Catalog, goal: list[str], available: list[str] | None = None) -> Plan:
    """Backward chain from the goal to an ordered, executable step list.

    The frontier reported is the set of leaf inputs that no tool provides and
    the caller does not already hold, plus any goal item with no provider.
    Cycles are detected on the current resolution stack and reported as
    unresolved instead of looping.
    """
    have = {catalog.canonical(i) for i in (available or [])}
    goal = [catalog.canonical(g) for g in goal]
    result, _ = _run_plan(catalog, goal, have)
    return result


@dataclass(frozen=True)
class InputSource:
    """Where one step input comes from: ``holdings`` or an earlier step."""

    item: str
    source: str


@dataclass(frozen=True)
class RejectedAlternative:
    """Another provider of the needed item, and why it was not chosen."""

    name: str
    reason: str
    unmet_inputs: tuple[str, ...]
    cost: float
    also_planned: bool = False


@dataclass(frozen=True)
class StepExplanation:
    step: str
    needed_for: tuple[str, ...]
    provides: tuple[str, ...]
    serves: tuple[str, ...]
    why: str
    inputs: tuple[InputSource, ...]
    alternatives: tuple[RejectedAlternative, ...]
    cost: float


@dataclass(frozen=True)
class PlanExplanation:
    goal: tuple[str, ...]
    holdings: tuple[str, ...]
    steps: tuple[StepExplanation, ...]
    frontier: tuple[str, ...]
    unresolved: tuple[str, ...]
    total_cost: float

    @property
    def complete(self) -> bool:
        return not self.unresolved

    @property
    def step_names(self) -> list[str]:
        return [step.step for step in self.steps]

    def as_dict(self) -> dict:
        return {
            "goal": list(self.goal),
            "holdings": list(self.holdings),
            "complete": self.complete,
            "total_cost": self.total_cost,
            "frontier": list(self.frontier),
            "unresolved": list(self.unresolved),
            "steps": [
                {
                    "step": step.step,
                    "needed_for": list(step.needed_for),
                    "provides": list(step.provides),
                    "serves": list(step.serves),
                    "why": step.why,
                    "cost": step.cost,
                    "inputs": [
                        {"item": source.item, "source": source.source}
                        for source in step.inputs
                    ],
                    "alternatives": [
                        {
                            "name": alt.name,
                            "reason": alt.reason,
                            "unmet_inputs": list(alt.unmet_inputs),
                            "cost": alt.cost,
                            "also_planned": alt.also_planned,
                        }
                        for alt in step.alternatives
                    ],
                }
                for step in self.steps
            ],
        }

    def render(self) -> str:
        lines = [
            f"goal: {', '.join(self.goal)}",
            f"holdings: {', '.join(self.holdings) or 'none'}",
        ]
        if not self.steps:
            lines.append(
                "steps: none (goal already held)"
                if self.complete
                else "steps: none planned"
            )
        for index, step in enumerate(self.steps, start=1):
            lines.append(f"{index}. {step.step} (cost {step.cost:.1f})")
            lines.append(f"   why: {step.why}")
            for source in step.inputs:
                origin = (
                    "from holdings"
                    if source.source == "holdings"
                    else f"from earlier step {source.source}"
                )
                lines.append(f"   input {source.item}: {origin}")
            if not step.inputs:
                lines.append("   inputs: none")
            for alt in step.alternatives:
                lines.append(f"   rejected {alt.name}: {alt.reason}")
        lines.append(f"frontier: {', '.join(self.frontier) or 'none'}")
        lines.append(f"unresolved: {', '.join(self.unresolved) or 'none'}")
        lines.append(f"total cost: {self.total_cost:.1f}")
        lines.append(f"complete: {self.complete}")
        return "\n".join(lines)


def _provider_key(tool: Tool, have: frozenset[str]) -> tuple[int, float, str]:
    return (len([i for i in tool.inputs if i not in have]), tool.cost, tool.name)


def _rejection_reason(chosen: Tool, alternative: Tool, have: frozenset[str]) -> str:
    chosen_unmet = [i for i in chosen.inputs if i not in have]
    alt_unmet = [i for i in alternative.inputs if i not in have]
    if len(alt_unmet) > len(chosen_unmet):
        return (
            f"more unmet inputs at selection time "
            f"({len(alt_unmet)} vs {len(chosen_unmet)}: {', '.join(alt_unmet)})"
        )
    if alternative.cost > chosen.cost:
        return (
            f"same unmet input count ({len(alt_unmet)}), "
            f"higher cost ({alternative.cost:.1f} vs {chosen.cost:.1f})"
        )
    return (
        f"same unmet input count ({len(alt_unmet)}) and cost "
        f"({alternative.cost:.1f}), name sorts after {chosen.name}"
    )


def explain_plan(
    catalog: Catalog, goal: list[str], available: list[str] | None = None
) -> PlanExplanation:
    """Plan, and explain every step of the planned chain.

    For each step the explanation states which needed item triggered the
    choice, which later steps or goal items its outputs serve, where each
    input comes from (initial holdings or a named earlier step), and which
    alternative providers of the needed item were rejected and why. The
    rejection reason uses the holdings snapshot at selection time, which
    includes outputs of subtrees planned earlier in the same run, so it
    matches the provider rule that actually made the choice: fewest unmet
    inputs, then lowest cost, then name.

    A tool planned once can serve several consumers; that is listed under
    ``serves`` instead of duplicating the step. An alternative that was
    still planned for a different item is flagged ``also_planned`` rather
    than presented as unused. An incomplete plan explains the steps that
    did plan and reports the frontier and unresolved items; a step whose
    inputs never resolved is not in the chain and is not explained as if
    it were.
    """
    if (
        not isinstance(goal, list)
        or not goal
        or not all(isinstance(g, str) and g for g in goal)
    ):
        raise ValueError("goal must be a non empty list of non empty strings")
    if available is not None and (
        not isinstance(available, list)
        or not all(isinstance(a, str) and a for a in available)
    ):
        raise ValueError("available must be a list of non empty strings")
    holdings = tuple(dict.fromkeys(catalog.canonical(i) for i in (available or [])))
    goals = tuple(dict.fromkeys(catalog.canonical(g) for g in goal))
    result, decisions = _run_plan(catalog, list(goals), set(holdings))
    planned_names = set(result.steps)

    explanations: list[StepExplanation] = []
    produced_by: dict[str, str] = {}
    for position, name in enumerate(result.steps):
        tool = catalog.by_name[name]
        decision = decisions[name]
        inputs = tuple(
            InputSource(
                item=item,
                source="holdings" if item in holdings else produced_by.get(item, "unresolved"),
            )
            for item in tool.inputs
        )
        serves: list[str] = []
        for output in tool.outputs:
            consumers = [
                later
                for later in result.steps[position + 1 :]
                if output in catalog.by_name[later].inputs
            ]
            if output in goals:
                consumers.append("goal")
            for consumer in consumers:
                entry = f"{output} for {consumer}"
                if entry not in serves:
                    serves.append(entry)
        alternatives = tuple(
            RejectedAlternative(
                name=alt.name,
                reason=_rejection_reason(tool, alt, decision.have),
                unmet_inputs=tuple(i for i in alt.inputs if i not in decision.have),
                cost=alt.cost,
                also_planned=alt.name in planned_names,
            )
            for alt in sorted(
                (t for t in catalog.providers.get(decision.item, []) if t.name != name),
                key=lambda t: _provider_key(t, decision.have),
            )
        )
        chosen_unmet = [i for i in tool.inputs if i not in decision.have]
        if alternatives:
            choice = (
                f"chosen over {len(alternatives)} alternative provider(s) of "
                f"{decision.item} with {len(chosen_unmet)} unmet input(s) at "
                f"selection time and cost {tool.cost:.1f} "
                f"(fewest unmet inputs, then lowest cost, then name)"
            )
        else:
            choice = f"only provider of {decision.item}"
        serves_text = (
            f"provides {', '.join(serves)}" if serves else f"provides {decision.item}"
        )
        explanations.append(
            StepExplanation(
                step=name,
                needed_for=(decision.item,),
                provides=tool.outputs,
                serves=tuple(serves),
                why=f"{serves_text}; {choice}",
                inputs=inputs,
                alternatives=alternatives,
                cost=tool.cost,
            )
        )
        for output in tool.outputs:
            produced_by.setdefault(output, name)
    return PlanExplanation(
        goal=goals,
        holdings=holdings,
        steps=tuple(explanations),
        frontier=tuple(result.frontier),
        unresolved=tuple(result.unresolved),
        total_cost=result.total_cost,
    )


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


@dataclass(frozen=True)
class BudgetDiscovery:
    """Providers chosen under a cost budget, and what they cover.

    ``covered`` means a selected provider outputs the prerequisite. It does
    not mean the prerequisite has been produced: the provider may itself
    need inputs that are still uncovered, and selection order is not an
    execution order. Use ``plan`` for an executable step order.
    """

    policy: str
    budget: float
    selected: tuple[str, ...] = ()
    covered: tuple[str, ...] = ()
    uncovered: tuple[str, ...] = ()
    spent: float = 0.0

    @property
    def remaining(self) -> float:
        return round(self.budget - self.spent, 10)

    @property
    def fully_covered(self) -> bool:
        return not self.uncovered

    @property
    def coverage_rate(self) -> float:
        total = len(self.covered) + len(self.uncovered)
        return len(self.covered) / total if total else 1.0

    def as_dict(self) -> dict:
        return {
            "policy": self.policy,
            "budget": self.budget,
            "selected": list(self.selected),
            "covered": list(self.covered),
            "uncovered": list(self.uncovered),
            "spent": self.spent,
            "remaining": self.remaining,
            "fully_covered": self.fully_covered,
            "coverage_rate": round(self.coverage_rate, 3),
        }


def _needed_prerequisites(
    catalog: Catalog, goals: list[str], have: set[str], chosen: dict[str, Tool]
) -> set[str]:
    """Prerequisites implied by the goal and the providers chosen so far.

    An item covered by a chosen provider expands through that provider, so
    prerequisites only needed by a provider that was not chosen drop out
    instead of staying uncovered forever. An item with no chosen provider
    expands through the canonical provider, so deeper prerequisites are
    visible before their parent is covered. A goal item with no provider at
    all is reported as uncovered itself, since its prerequisites are
    unknowable. Held items are never prerequisites.
    """
    goal_set = set(goals)
    needed: set[str] = set()
    seen: set[str] = set()
    stack = list(goals)
    while stack:
        item = stack.pop()
        if item in have or item in seen:
            continue
        seen.add(item)
        tool = chosen.get(item) or catalog.provider_for(item, have)
        if item not in goal_set or tool is None:
            needed.add(item)
        if tool is not None:
            stack.extend(tool.inputs)
    return needed


def discover_within_budget(
    catalog: Catalog,
    goal: list[str],
    budget: float,
    available: list[str] | None = None,
    policy: str = "coverage_per_cost",
) -> BudgetDiscovery:
    """Choose frontier providers under a cost budget.

    The candidate pool is only tools that output at least one currently
    uncovered prerequisite, so a cheap distractor that covers nothing is
    never selected by either policy. The coverage per cost policy picks,
    each round, the affordable provider covering the most new prerequisites
    per unit cost. Ties break toward more new prerequisites covered, then
    lower cost, then name, so the result is deterministic. The cheapest
    first baseline picks the cheapest affordable provider in the same pool,
    ties toward more new prerequisites covered, then name.

    This is a greedy heuristic, not an optimal knapsack solve. It can miss
    a combination that covers more within the same budget, which is why the
    report states covered, uncovered, and spent instead of claiming the
    best possible set. Selecting a provider can also add prerequisites:
    its unmet inputs join the uncovered set until a selected provider
    covers them, and prerequisites made obsolete by the choice drop out.
    """
    if policy not in ("coverage_per_cost", "cheapest_first"):
        raise ValueError("policy must be coverage_per_cost or cheapest_first")
    if (
        isinstance(budget, bool)
        or not isinstance(budget, (int, float))
        or not math.isfinite(budget)
        or budget < 0
    ):
        raise ValueError("budget must be a finite number of at least 0")
    if (
        not isinstance(goal, list)
        or not goal
        or not all(isinstance(g, str) and g for g in goal)
    ):
        raise ValueError("goal must be a non empty list of non empty strings")
    if available is not None and (
        not isinstance(available, list)
        or not all(isinstance(a, str) and a for a in available)
    ):
        raise ValueError("available must be a list of non empty strings")
    have = {catalog.canonical(i) for i in (available or [])}
    goals = list(dict.fromkeys(catalog.canonical(g) for g in goal))
    budget = float(budget)
    selected: list[str] = []
    chosen: dict[str, Tool] = {}
    spent = 0.0
    while True:
        needed = _needed_prerequisites(catalog, goals, have, chosen)
        covered = {item for item in needed if item in chosen}
        uncovered = needed - covered
        if not uncovered:
            break
        candidates = []
        for tool in catalog.tools:
            if tool.name in selected or tool.cost > budget - spent + 1e-9:
                continue
            newly = set(tool.outputs) & uncovered
            if newly:
                candidates.append((tool, len(newly)))
        if not candidates:
            break
        if policy == "coverage_per_cost":
            tool, _ = min(
                candidates,
                key=lambda pair: (
                    -Fraction(pair[1]) / Fraction(pair[0].cost),
                    -pair[1],
                    pair[0].cost,
                    pair[0].name,
                ),
            )
        else:
            tool, _ = min(
                candidates,
                key=lambda pair: (pair[0].cost, -pair[1], pair[0].name),
            )
        selected.append(tool.name)
        spent += tool.cost
        for output in tool.outputs:
            chosen.setdefault(output, tool)
    needed = _needed_prerequisites(catalog, goals, have, chosen)
    covered = {item for item in needed if item in chosen}
    return BudgetDiscovery(
        policy=policy,
        budget=budget,
        selected=tuple(selected),
        covered=tuple(sorted(covered)),
        uncovered=tuple(sorted(needed - covered)),
        spent=round(spent, 10),
    )


def evaluate_budget_discovery(cases: list[dict]) -> dict:
    """Run both budget policies over identical cases and aggregate the gap.

    Each case carries a catalog, a goal, optional holdings, and a required
    budget. The cheapest first baseline sees the same candidate pool and
    the same budget, so any gap is attributable to the selection rule.
    """
    if not cases:
        raise ValueError("at least one case is required")
    summary: dict[str, dict] = {}
    for policy in ("cheapest_first", "coverage_per_cost"):
        runs = []
        for case in cases:
            if not isinstance(case, dict) or "budget" not in case:
                raise ValueError("each budget case needs a budget")
            catalog = Catalog.from_dict(case["catalog"])
            runs.append(
                discover_within_budget(
                    catalog,
                    case["goal"],
                    case["budget"],
                    case.get("available", []),
                    policy=policy,
                )
            )
        summary[policy] = {
            "cases": len(runs),
            "fully_covered": sum(1 for r in runs if r.fully_covered),
            "fully_covered_rate": round(
                sum(1 for r in runs if r.fully_covered) / len(runs), 3
            ),
            "mean_covered": round(sum(len(r.covered) for r in runs) / len(runs), 3),
            "mean_uncovered": round(
                sum(len(r.uncovered) for r in runs) / len(runs), 3
            ),
            "mean_spent": round(sum(r.spent for r in runs) / len(runs), 3),
            "mean_coverage_rate": round(
                sum(r.coverage_rate for r in runs) / len(runs), 3
            ),
            "mean_selected": round(sum(len(r.selected) for r in runs) / len(runs), 3),
        }
    return summary

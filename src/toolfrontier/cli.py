"""Command line entry points: plan, explain, discover, evaluate, list, triage, budget."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import (
    RISKS,
    Catalog,
    discover,
    discover_within_budget,
    evaluate,
    explain_plan,
    list_tools,
    plan,
    triage_report,
)


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _catalog_from(raw: dict) -> Catalog:
    return Catalog.from_dict(raw["catalog"] if isinstance(raw, dict) and "catalog" in raw else raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="toolfrontier")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "explain", "discover"):
        p = sub.add_parser(name)
        p.add_argument("case")
    ev = sub.add_parser("evaluate")
    ev.add_argument("cases")
    ls = sub.add_parser("list")
    ls.add_argument("case")
    ls.add_argument("--risk", choices=RISKS)
    ls.add_argument("--requires", action="append", default=[])
    ls.add_argument("--sort", choices=("name", "risk", "cost", "inputs"), default="name")
    ls.add_argument("--limit", type=int, default=20)
    ls.add_argument("--cursor")
    tr = sub.add_parser("triage")
    tr.add_argument("case")
    bg = sub.add_parser("budget")
    bg.add_argument("case")
    bg.add_argument("--budget", type=float, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            page = list_tools(
                _catalog_from(_load(args.case)),
                risk=args.risk,
                requires=args.requires,
                sort=args.sort,
                limit=args.limit,
                cursor=args.cursor,
            )
            for tool in page.tools:
                print(
                    f"{tool.name} risk {tool.risk} "
                    f"inputs {','.join(tool.inputs) or 'none'} "
                    f"outputs {','.join(tool.outputs) or 'none'}"
                )
            print(f"total: {page.total}")
            print("next cursor:", page.next_cursor or "none")
            return 0
        if args.command == "triage":
            report = triage_report(_catalog_from(_load(args.case)))
            print(f"total: {report.total}")
            for risk in RISKS:
                print(f"{risk}: {report.counts[risk]} {', '.join(report.groups[risk]) or 'none'}")
            print("needs review:", ", ".join(report.needs_review) or "none")
            return 0
        if args.command == "budget":
            case = _load(args.case)
            catalog = Catalog.from_dict(case["catalog"])
            for policy in ("cheapest_first", "coverage_per_cost"):
                run = discover_within_budget(
                    catalog,
                    case["goal"],
                    args.budget,
                    case.get("available", []),
                    policy=policy,
                )
                print(
                    f"{policy}: selected {', '.join(run.selected) or 'none'} "
                    f"covered {', '.join(run.covered) or 'none'} "
                    f"uncovered {', '.join(run.uncovered) or 'none'} "
                    f"spent {run.spent:.1f} remaining {run.remaining:.1f} "
                    f"fully covered {run.fully_covered}"
                )
            return 0
        if args.command == "evaluate":
            raw = _load(args.cases)
            cases = raw["cases"] if isinstance(raw, dict) else raw
            summary = evaluate(cases)
            for policy, row in summary.items():
                print(
                    f"{policy}: completed {row['completed']}/{row['cases']} "
                    f"rate {row['completion_rate']:.3f} "
                    f"mean retrievals {row['mean_retrievals']:.3f} "
                    f"on frontier {row['mean_on_frontier_rate']:.3f} "
                    f"wasted {row['mean_wasted']:.3f}"
                )
            return 0
        case = _load(args.case)
        catalog = Catalog.from_dict(case["catalog"])
        if args.command == "explain":
            explanation = explain_plan(catalog, case["goal"], case.get("available", []))
            print(explanation.render())
            return 0 if explanation.complete else 1
        if args.command == "plan":
            result = plan(catalog, case["goal"], case.get("available", []))
            print("steps:", " -> ".join(result.steps) or "none")
            print("frontier:", ", ".join(result.frontier) or "none")
            print("unresolved:", ", ".join(result.unresolved) or "none")
            print(f"total cost: {result.total_cost:.1f}")
            print("complete:", result.complete)
            return 0 if result.complete else 1
        for policy in ("relevance", "frontier"):
            run = discover(
                catalog,
                case.get("task", ""),
                case["goal"],
                case.get("available", []),
                cap=int(case.get("cap", 20)),
                policy=policy,
            )
            print(
                f"{policy}: completed {run.completed} retrievals {len(run.retrievals)} "
                f"on frontier {run.on_frontier_rate:.3f} wasted {run.wasted} "
                f"executed {' -> '.join(run.executed) or 'none'}"
            )
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

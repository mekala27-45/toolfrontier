"""Command line entry points: plan, discover, evaluate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import Catalog, discover, evaluate, plan


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="toolfrontier")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "discover"):
        p = sub.add_parser(name)
        p.add_argument("case")
    ev = sub.add_parser("evaluate")
    ev.add_argument("cases")
    args = parser.parse_args(argv)
    try:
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

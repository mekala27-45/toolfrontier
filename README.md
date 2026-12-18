# toolfrontier

I built toolfrontier because relevance search over a large tool catalog keeps returning tools that sound like the task and cannot run yet. Booking a room needs a payment token and a verified guest. Neither phrase appears in "book a room for a guest stay", so a relevance ranker spends its retrieval budget on photos, reviews, and weather while the tools that unblock execution sit further down the list.

toolfrontier separates two decisions that relevance ranking merges:

- **Target selection.** Which typed capability is needed next. This is derived backward from the goal: the frontier is the set of unmet inputs on some path to the goal, and discovery retrieves a provider for a frontier item first.
- **Query rendering.** How a retrieval query is phrased for that target. That stays with whatever catalog search the caller already runs.

## Quick start

No dependencies. Python 3.11 or newer.

```bash
PYTHONPATH=src python3 -m toolfrontier plan examples/booking.json
PYTHONPATH=src python3 -m toolfrontier discover examples/booking.json
PYTHONPATH=src python3 -m toolfrontier evaluate examples/cases.json
PYTHONPATH=src python3 -m toolfrontier triage examples/booking.json
PYTHONPATH=src python3 -m toolfrontier list examples/booking.json --risk write
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Verified output:

```text
steps: search_rooms -> scan_document -> verify_guest -> tokenize_card -> book_room
frontier: none
unresolved: none
total cost: 5.0
complete: True
```

```text
relevance: completed False retrievals 6 on frontier 0.333 wasted 4 executed weather -> search_rooms -> room_photos -> room_reviews
frontier: completed True retrievals 5 on frontier 1.000 wasted 0 executed scan_document -> verify_guest -> tokenize_card -> search_rooms -> book_room
```

Both policies share the same executor and the same retrieval cap. They differ only in which tool is retrieved next, so the gap is attributable to target selection alone.

## Evaluation

`evaluate` runs both policies over identical cases: the booking case plus three generated chains with task sounding distractors at every depth.

Verified output at 4 cases:

```text
relevance: completed 0/4 rate 0.000 mean retrievals 5.250 on frontier 0.237 wasted 4.000
frontier: completed 4/4 rate 1.000 mean retrievals 4.250 on frontier 1.000 wasted 0.000
```

These are synthetic catalogs with typed inputs. They verify the selection mechanism. They do not measure any real catalog or model.

## Use as a library

```python
from toolfrontier import Catalog, discover, plan

catalog = Catalog.from_dict({"tools": [
    {"name": "book_room", "inputs": ["room_id", "payment_token"], "outputs": ["booking"]},
    {"name": "search_rooms", "inputs": ["city"], "outputs": ["room_id"]},
    {"name": "tokenize_card", "inputs": ["card_number"], "outputs": ["payment_token"]},
]})
plan(catalog, ["booking"], ["city", "card_number"]).steps
# ['search_rooms', 'tokenize_card', 'book_room']
```

Provider choice prefers fewer unmet inputs, then lower cost, then name, so plans are deterministic. Cycles and missing leaf inputs are reported as unresolved with the leaf frontier named, never looped on and never silently dropped. A step is only planned once every input resolves.

## Limits, stated plainly

- Inputs and outputs are exact typed names after alias canonicalization. Declare aliases in the catalog to connect names that mean the same thing, for example guest-id to guest_id. Alias chains are rejected so the mapping stays one hop and auditable. Names with no alias still do not connect.
- The frontier policy assumes the catalog graph is known. When only search access exists, the frontier still names what to search for, but provider quality depends on the search layer.
- Cost is a single scalar per tool. Latency and failure probability are not modeled yet. Side effect risk is only as good as the declaration: an undeclared tool is reported unknown for review, never assumed read only, and a declared read only tool is not verified against its implementation.
- Execution is simulated as deterministic. A tool that fails at runtime needs replanning from the new frontier, which the plan API supports by calling it again with updated holdings.

## Layout

- `src/toolfrontier/core.py` — catalog, backward planning, discovery policies, evaluation, listing and triage
- `src/toolfrontier/cli.py` — plan, discover, evaluate, list, and triage commands
- `examples/booking.json` — one case with semantically distant prerequisites
- `examples/cases.json` — evaluation set with distractor chains
- `tests/test_toolfrontier.py` — 30 tests, including cycle, cap, provider choice, and triage cases

See ARCHITECTURE.md for the design.

## Catalog import and aliases

`Catalog.from_mcp_tools` imports a Model Context Protocol style tool list. Required input schema properties become typed inputs and output schema properties become typed outputs. A tool with no output schema provides a single result item named after the tool, so it can still sit on a frontier.

Aliases canonicalize type names at catalog load, in goals, and in holdings:

```python
catalog = Catalog.from_dict({
    "aliases": {"guest-id": "guest_id"},
    "tools": [
        {"name": "book", "inputs": ["guest-id"], "outputs": ["booking"]},
        {"name": "verify", "inputs": ["passport"], "outputs": ["guest_id"]},
    ],
})
plan(catalog, ["booking"], ["passport"]).complete  # True
```

## Catalog listing and triage

A gateway or reviewer screening a catalog needs the findings list before any tool runs: which tools write, which are destructive, and which never declared either. Tools declare `read_only` and `destructive` in catalog JSON, or `readOnlyHint` and `destructiveHint` annotations in a Model Context Protocol tool list. Risk resolves to destructive, unknown, write, or read. Undeclared is unknown, never read, and a destructive declaration wins over a contradictory read only declaration.

`list_tools` filters by risk and by required typed inputs, sorts stably by name, risk, cost, or input count with name breaking every tie, and pages with an opaque cursor bound to that filter and sort. A cursor from a different listing is rejected instead of paging the wrong set.

```python
from toolfrontier import list_tools, triage_report

page = list_tools(catalog, risk="write", requires="room_id", sort="risk", limit=20)
page.names, page.total, page.next_cursor
report = triage_report(catalog)
report.counts, report.needs_review
```

Verified output on the booking catalog:

```text
$ PYTHONPATH=src python3 -m toolfrontier triage examples/booking.json
total: 9
destructive: 0 none
unknown: 0 none
write: 2 book_room, tokenize_card
read: 7 room_photos, room_reviews, scan_document, search_rooms, translate, verify_guest, weather
needs review: none
```

`needs_review` lists destructive and unknown tools in screening order, so an undeclared tool surfaces for a decision instead of passing as safe by default.

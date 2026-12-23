# toolfrontier

I built toolfrontier because relevance search over a large tool catalog keeps returning tools that sound like the task and cannot run yet. Booking a room needs a payment token and a verified guest. Neither phrase appears in "book a room for a guest stay", so a relevance ranker spends its retrieval budget on photos, reviews, and weather while the tools that unblock execution sit further down the list.

toolfrontier separates two decisions that relevance ranking merges:

- **Target selection.** Which typed capability is needed next. This is derived backward from the goal: the frontier is the set of unmet inputs on some path to the goal, and discovery retrieves a provider for a frontier item first.
- **Query rendering.** How a retrieval query is phrased for that target. That stays with whatever catalog search the caller already runs.

## Quick start

No dependencies. Python 3.11 or newer.

```bash
PYTHONPATH=src python3 -m toolfrontier plan examples/booking.json
PYTHONPATH=src python3 -m toolfrontier explain examples/booking.json
PYTHONPATH=src python3 -m toolfrontier discover examples/booking.json
PYTHONPATH=src python3 -m toolfrontier evaluate examples/cases.json
PYTHONPATH=src python3 -m toolfrontier triage examples/booking.json
PYTHONPATH=src python3 -m toolfrontier list examples/booking.json --risk write
PYTHONPATH=src python3 -m toolfrontier budget examples/booking.json --budget 3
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

- `src/toolfrontier/core.py` — catalog, backward planning, plan explanation, discovery policies, budget constrained discovery, evaluation, listing and triage
- `src/toolfrontier/cli.py` — plan, explain, discover, evaluate, list, triage, and budget commands
- `examples/booking.json` — one case with semantically distant prerequisites
- `examples/cases.json` — evaluation set with distractor chains
- `tests/test_toolfrontier.py` — 49 tests, including cycle, cap, provider choice, plan explanation, triage, and budget cases

See ARCHITECTURE.md for the design.

## Plan explanation

A step list says what runs. It does not say why that provider was chosen over another one, or where each input comes from, and both questions matter when a reviewer has to approve a chain before it runs. `explain_plan` runs the same backward planner and records each provider choice at the moment it is made. Per step it reports the needed item that triggered the choice, which later steps or goal items the outputs serve, the source of every input (initial holdings or a named earlier step), and every alternative provider of the needed item with the reason it was rejected.

The rejection reason uses the holdings snapshot at selection time, which includes outputs of subtrees planned earlier in the same run. Judging alternatives against the initial holdings would misstate the choice whenever an earlier step produced an input in between. The provider rule being explained is the planner rule itself: fewest unmet inputs, then lowest cost, then name.

```python
from toolfrontier import Catalog, explain_plan

catalog = Catalog.from_dict({"tools": [
    {"name": "hard", "inputs": ["p", "q"], "outputs": ["x"], "cost": 1},
    {"name": "easy", "inputs": ["p"], "outputs": ["x"], "cost": 5},
]})
print(explain_plan(catalog, ["x"], ["p"]).render())
```

Verified output:

```text
goal: x
holdings: p
1. easy (cost 5.0)
   why: provides x for goal; chosen over 1 alternative provider(s) of x with 0 unmet input(s) at selection time and cost 5.0 (fewest unmet inputs, then lowest cost, then name)
   input p: from holdings
   rejected hard: more unmet inputs at selection time (1 vs 0: q)
frontier: none
unresolved: none
total cost: 5.0
complete: True
```

`easy` costs more and still wins, because cost only breaks ties after unmet input count. The explanation states that instead of leaving a reviewer to guess whether the expensive provider was a mistake.

On the booking case, `explain` names the source of every input in the chain:

```bash
PYTHONPATH=src python3 -m toolfrontier explain examples/booking.json
```

```text
goal: booking
holdings: city, dates, document_image, card_number
1. search_rooms (cost 1.0)
   why: provides room_id for book_room; only provider of room_id
   input city: from holdings
   input dates: from holdings
2. scan_document (cost 1.0)
   why: provides passport_scan for verify_guest; only provider of passport_scan
   input document_image: from holdings
3. verify_guest (cost 1.0)
   why: provides guest_id for book_room; only provider of guest_id
   input passport_scan: from earlier step scan_document
4. tokenize_card (cost 1.0)
   why: provides payment_token for book_room; only provider of payment_token
   input card_number: from holdings
5. book_room (cost 1.0)
   why: provides booking for goal; only provider of booking
   input room_id: from earlier step search_rooms
   input guest_id: from earlier step verify_guest
   input payment_token: from earlier step tokenize_card
frontier: none
unresolved: none
total cost: 5.0
complete: True
```

Two honesty rules keep the explanation from overstating the plan. A tool planned once that serves several consumers is explained once with every consumer listed under `serves`, and an alternative provider that was still planned for a different item is flagged `also_planned` instead of presented as unused. An incomplete plan explains only the steps that did plan and reports the frontier and unresolved items; a step whose inputs never resolved is not explained as if it were in the chain, and a planned step whose consumer never planned shows no planned consumer yet. `as_dict()` gives the same explanation as plain data for a review interface. The explanation covers provider choice and input provenance only. It does not claim the chosen chain is globally cheapest, since provider choice is the greedy rule stated above.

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

## Budget constrained discovery

A retrieval cap counts tools. A cost budget counts what the tools cost, and the two bind differently when one provider covers several prerequisites at once. `discover_within_budget` chooses frontier providers under a cost budget: each round it picks the affordable provider covering the most new prerequisites per unit cost. Ties break toward more new prerequisites covered, then lower cost, then name, so a run is deterministic. The candidate pool is only tools that output a currently uncovered prerequisite, so a cheap distractor that covers nothing is never selected.

The report states selected providers in selection order, covered prerequisites, uncovered prerequisites, spent, and remaining. Covered means a selected provider outputs the prerequisite. It does not mean the prerequisite has been produced, since that provider may need inputs that are still uncovered, and selection order is not an execution order. Use `plan` for an executable step order. Choosing a provider also reshapes the prerequisite set: its unmet inputs join the uncovered set until covered, and prerequisites only needed by a provider that was not chosen drop out instead of staying uncovered.

```python
from toolfrontier import Catalog, discover_within_budget

catalog = Catalog.from_dict({"tools": [
    {"name": "make_report", "inputs": ["a", "b", "c"], "outputs": ["report"], "cost": 1},
    {"name": "bundle", "inputs": ["raw"], "outputs": ["a", "b", "c"], "cost": 3},
    {"name": "single_a", "inputs": ["raw"], "outputs": ["a"], "cost": 2},
    {"name": "single_b", "inputs": ["raw"], "outputs": ["b"], "cost": 2},
    {"name": "single_c", "inputs": ["raw"], "outputs": ["c"], "cost": 2},
]})
run = discover_within_budget(catalog, ["report"], budget=4, available=["raw"])
run.selected, run.covered, run.uncovered, run.spent, run.remaining
# ('bundle',) ('a', 'b', 'c') () 3.0 1.0
```

Cheapest first is the baseline, run over the same candidate pool and the same budget through `policy="cheapest_first"` or aggregated by `evaluate_budget_discovery`. On the case above it buys single_a and single_b, spends the full 4.0, and leaves c uncovered, because each single is cheaper than the bundle while covering a third as much. Verified over that case plus the booking case at budget 3, where both policies cover 3 of 4 prerequisites for 3.0 and guest_id stays uncovered:

```text
cheapest_first: fully covered 0/2 mean covered 2.5 mean uncovered 1.0 mean spent 3.5 mean coverage rate 0.708
coverage_per_cost: fully covered 1/2 mean covered 3.0 mean uncovered 0.5 mean spent 3.0 mean coverage rate 0.875
```

```bash
PYTHONPATH=src python3 -m toolfrontier budget examples/booking.json --budget 3
```

```text
cheapest_first: selected scan_document, search_rooms, tokenize_card covered passport_scan, payment_token, room_id uncovered guest_id spent 3.0 remaining 0.0 fully covered False
coverage_per_cost: selected scan_document, search_rooms, tokenize_card covered passport_scan, payment_token, room_id uncovered guest_id spent 3.0 remaining 0.0 fully covered False
```

This is a greedy heuristic, not an optimal knapsack solve. It can miss a combination that covers more within the same budget, which is why the report states covered, uncovered, and spent rather than claiming the best possible set. A goal with no provider is reported uncovered itself, since its prerequisites are unknowable. A budget of 0 selects nothing and reports every prerequisite uncovered. Negative, non finite, and non numeric budgets are rejected.

## Capability risk scoring

Catalog triage reads what a tool declares. Capability risk scoring reads what a tool definition shows. `score_tool` matches the name, the description, and the input schema property names and descriptions of a Model Context Protocol style tool against signal phrases for file read, file write or upload, network access, shell or exec, delete, credential access, and payment. Each matched capability adds a fixed weight. Every match keeps a reason naming the phrase and where it matched, so a reviewer sees why a tool scored the way it did instead of trusting a bare number.

```python
from toolfrontier import approval_queue, score_tools

tools = [
    {"name": "read_file", "description": "Read a file from disk",
     "inputSchema": {"properties": {"path": {}}}},
    {"name": "run_shell", "description": "Execute a shell command",
     "inputSchema": {"properties": {"command": {}}}},
    {"name": "frobnicate", "description": "Does a thing",
     "inputSchema": {"properties": {"value": {}}}},
]
for risk in score_tools(tools):
    print(risk.name, risk.score, risk.level, risk.capabilities, risk.requires_approval)
print(approval_queue(tools))
```

Verified output:

```text
run_shell 45 high ('shell_exec',) True
frobnicate 40 high () True
read_file 10 low ('file_read',) False
('run_shell', 'frobnicate')
```

Two rules keep the score conservative. A tool with no capability signal and no read only declaration is unknown. Unknown scores 40 with approval recommended, never as safe by default. A read only hint never lowers a score that the name, description, or schema earned. The hint is a claim and the schema is evidence, so the conflict is recorded as a reason and the signals win. A destructive hint holds the score at a floor of 60. Scoring is a pure function of the definition, and `score_tools` sorts by score then name, so a screening report is stable between runs. The score reads the definition only. It does not verify what the tool does when it runs.

## Approval policy bundles

Scoring tools one at a time leaves a reviewer with verdicts and no single artifact to approve or compare against last week. `build_policy_bundle` folds a tool list into sorted allow, approval required, and deny lists. Critical tools are denied. High risk and unknown tools need approval, and so does any tool with a shell, credential, payment, delete, or file write capability, even below the score line. Every entry keeps its level, score, capabilities, and reasons. The bundle hash covers the canonical entries and rules, so listing order cannot change it, and `diff_policy_bundles` names the tools that gained or lost an approval requirement between two bundles. `validate_policy_bundle` rejects any bundle, built or loaded, that places a critical tool in allow.

```python
from toolfrontier import build_policy_bundle

bundle = build_policy_bundle(tools)
print(bundle.render())
```

Verified output on a reader, a shell tool, and a shell plus credential plus delete tool:

```text
bundle: e9a0b904bdd750a528805a492c95a8aa2c630f7c1d28ccd3ae83f1dc6fa1196f
allow: 1 read_file
approval_required: 1 run_shell
deny: 1 wipe_and_run
```

Rules can move capabilities or levels between lists through the `deny_capabilities`, `approval_capabilities`, `deny_levels`, and `approval_levels` arguments. Unknown rule values and duplicate tool names are rejected instead of silently ignored.

## Catalog snapshots

A policy bundle records what was approved. A catalog snapshot pins
each tool name to its capability risk score, level, capabilities, and
a hash of its definition, with a digest over the canonical form.
Diffing two snapshots names added, removed, and changed tools, and
calls out risk increases and gained capabilities separately, so a tool
that quietly gains a destructive behavior shows up in review.

Limits: snapshots compare definitions as declared. A tool whose
implementation changes behind an unchanged definition is invisible
until its declaration catches up.

## Policy coverage

A bundle lists every tool under allow, approval required, or deny.
Coverage folds that list into a decision by risk matrix, capability
counts per decision, approval share, and shape violations such as high
risk or undeclared tools allowed without approval.

Limits: coverage reads the bundle as written. It does not re-score
tools or check that the bundle matches the live catalog. Pair it with
a catalog snapshot diff for that.

## Plan cost breakdown

A discovery plan reports one total cost. The breakdown shows where it
sits: cost by scored risk level, approval steps and their cost share,
and the most expensive step. A step naming a tool absent from the
catalog counts as unknown risk and approval required, never assumed
cheap or safe.

Limits: step costs come from the plan as supplied. The report joins
risk onto those costs, it does not reprice the plan.

## Duplicate capability profiles

Catalogs grow by accretion until two tools share one capability
profile and split planner choices. Duplicate profiles group tools by
scored capability set and risk level and flag name collisions after
normalizing case and separators.

Limits: grouping uses declared capabilities. Tools in one group are
review candidates, not proof either one is redundant.

## Capability adoption

Risk scoring names what one tool can do. Adoption shows what the
whole catalog can do: share of tools per capability and the tools
stacking several high risk capabilities at once, which an approval
policy should meet first.

Limits: counts come from declared capabilities as scored. An
undeclared capability in an implementation stays invisible.

## Risk distribution

Approval policy is usually written against the riskiest tool.
Distribution shows whether that tool is an outlier or the norm:
level counts, median and tail scores, and the share above an
approval threshold.

Limits: scores come from capability scoring as declared. The
distribution adds no new scoring judgment.

## Tool aliases

Aliases keep old tool names working after a rename. Alias report
names dangling aliases, chains where an alias points at another
alias, and aliases shadowing a real tool name.

Limits: the report reads the alias mapping as supplied. It does not
resolve which name a planner will pick.

## Plan risk

Catalog risk scores tools. Plan risk scores the sequence a planner
chose: cumulative risk, riskiest step, approval steps in order, and
early risk share where a wrong step compounds.

Limits: steps are scored as declared. Sequence judgment adds no new
capability detection.

## Catalog churn

Snapshot diff names changed tools. Churn rates the change: turnover
share, capabilities gained and lost, and risk mass movement between
catalogs.

Limits: tools match by name. A renamed tool reads as one removal
and one addition.

## Approval load

Approval policy fails two ways: too little review, and so much
review that approvers rubber stamp. Approval load measures the
second: share of tools requiring approval and the capabilities
driving approvals.

Limits: requirements come from scoring as declared. The report
sizes load, it does not set policy.

## Unknown tools

A tool the scorer cannot classify is not a safe tool. It is an
unread one. Unknown tools names classification gaps and their share
of the catalog.

Limits: a rich description with no matched capability may be novel,
not safe.

# Architecture

## Problem

Large tool catalogs, including Model Context Protocol servers and agent skill packs, are usually searched by relevance to the task text. The capability needed next is often a prerequisite the task never mentions, so relevance ranking retrieves task sounding tools that cannot execute. Showing a model the list of unmet prerequisites does not by itself fix selection. The selection rule has to come from execution state.

## Design

Four layers, each deterministic and independently testable:

1. **Catalog.** Tools declare typed inputs and outputs. Validation rejects duplicate names, empty names, malformed input lists, and non positive costs at load time.
2. **Planning.** Backward chaining from the goal. Provider choice is fewest unmet inputs, then cost, then name. A step enters the plan only after all of its inputs resolve, so a plan never contains a tool whose prerequisites failed. Missing leaves form the reported frontier. Cycles on the resolution stack are reported as unresolved. The planner records each provider choice with the holdings snapshot at selection time, so `explain_plan` can state per step why that provider won, where each input comes from, and why each alternative provider was rejected under the same snapshot that made the choice.
3. **Discovery.** A capped retrieval loop with a shared executor. The relevance policy ranks by token overlap between the task and each tool name plus description. The frontier policy retrieves a provider for an unmet frontier item, preferring one that can execute immediately. On frontier rate and wasted retrievals are reported per run so the selection gap stays visible separate from completion.

4. **Listing and triage.** Tools may declare read only and destructive flags, directly or through Model Context Protocol annotations. Risk resolves to destructive, unknown, write, or read, with undeclared tools reported unknown rather than assumed safe. Listing filters by risk and required typed inputs, sorts stably with name breaking ties, and pages with a cursor bound to the filter and sort so a stale cursor cannot page a different set. The triage report groups every tool by risk with counts for all four classes and a review queue of destructive and unknown tools.

## Failure modes

- Unknown type names disconnect the graph. The frontier report names the exact leaf items, which is the list a catalog owner needs to fix aliases.
- A provider that looks cheapest by unmet count can still fail at runtime. Replanning from updated holdings is the recovery path.
- Distractor tools with high task overlap are the adversarial case for relevance and the normal case for frontier selection, since frontier targets are chosen by type, not text.

## Security and cost

No network, no dependencies, no secrets. Catalog files are plain JSON validated before use. Retrieval caps bound discovery cost, and plan cost sums declared tool costs.

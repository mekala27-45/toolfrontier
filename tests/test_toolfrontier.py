import json
import unittest
from pathlib import Path

from toolfrontier import (
    Catalog,
    discover,
    discover_within_budget,
    evaluate,
    evaluate_budget_discovery,
    list_tools,
    plan,
    triage_report,
)
from toolfrontier.cli import main

ROOT = Path(__file__).resolve().parents[1]


def booking():
    return json.loads((ROOT / "examples" / "booking.json").read_text())


class PlanTests(unittest.TestCase):
    def test_backward_chain_orders_providers_first(self):
        case = booking()
        result = plan(Catalog.from_dict(case["catalog"]), case["goal"], case["available"])
        self.assertTrue(result.complete)
        self.assertEqual(result.steps[-1], "book_room")
        self.assertLess(result.steps.index("scan_document"), result.steps.index("verify_guest"))

    def test_missing_leaf_is_frontier_and_unresolved(self):
        case = booking()
        result = plan(Catalog.from_dict(case["catalog"]), case["goal"], ["city", "dates"])
        self.assertFalse(result.complete)
        self.assertIn("document_image", result.frontier)
        self.assertIn("card_number", result.frontier)

    def test_goal_already_held_needs_no_steps(self):
        case = booking()
        result = plan(Catalog.from_dict(case["catalog"]), ["booking"], ["booking"])
        self.assertTrue(result.complete)
        self.assertEqual(result.steps, [])

    def test_cycle_is_reported_not_looped(self):
        catalog = Catalog.from_dict({"tools": [
            {"name": "a", "inputs": ["y"], "outputs": ["x"]},
            {"name": "b", "inputs": ["x"], "outputs": ["y"]},
        ]})
        result = plan(catalog, ["x"], [])
        self.assertFalse(result.complete)
        self.assertTrue(result.unresolved)

    def test_cheaper_provider_with_fewer_unmet_inputs_wins(self):
        catalog = Catalog.from_dict({"tools": [
            {"name": "hard", "inputs": ["p", "q"], "outputs": ["x"], "cost": 1},
            {"name": "easy", "inputs": ["p"], "outputs": ["x"], "cost": 5},
        ]})
        result = plan(catalog, ["x"], ["p"])
        self.assertEqual(result.steps, ["easy"])

    def test_duplicate_tool_names_rejected(self):
        with self.assertRaises(ValueError):
            Catalog.from_dict({"tools": [{"name": "a"}, {"name": "a"}]})

    def test_invalid_cost_rejected(self):
        with self.assertRaises(ValueError):
            Catalog.from_dict({"tools": [{"name": "a", "cost": 0}]})

    def test_empty_catalog_rejected(self):
        with self.assertRaises(ValueError):
            Catalog.from_dict({"tools": []})


class DiscoverTests(unittest.TestCase):
    def test_frontier_completes_where_relevance_stalls(self):
        case = booking()
        catalog = Catalog.from_dict(case["catalog"])
        rel = discover(catalog, case["task"], case["goal"], case["available"], cap=6, policy="relevance")
        fro = discover(catalog, case["task"], case["goal"], case["available"], cap=6, policy="frontier")
        self.assertFalse(rel.completed)
        self.assertTrue(fro.completed)
        self.assertEqual(fro.on_frontier_rate, 1.0)
        self.assertEqual(fro.wasted, 0)
        self.assertGreater(rel.wasted, 0)

    def test_cap_is_respected(self):
        case = booking()
        run = discover(Catalog.from_dict(case["catalog"]), case["task"], case["goal"], case["available"], cap=2)
        self.assertLessEqual(len(run.retrievals), 2)
        self.assertFalse(run.completed)
        self.assertTrue(run.frontier)

    def test_unknown_policy_rejected(self):
        case = booking()
        with self.assertRaises(ValueError):
            discover(Catalog.from_dict(case["catalog"]), "", ["booking"], policy="random")

    def test_evaluate_reports_both_policies(self):
        cases = json.loads((ROOT / "examples" / "cases.json").read_text())["cases"]
        summary = evaluate(cases)
        self.assertEqual(summary["frontier"]["completed"], 4)
        self.assertEqual(summary["relevance"]["completed"], 0)
        self.assertEqual(summary["frontier"]["mean_on_frontier_rate"], 1.0)

    def test_evaluate_empty_rejected(self):
        with self.assertRaises(ValueError):
            evaluate([])


class CliTests(unittest.TestCase):
    def test_cli_plan_and_evaluate(self):
        self.assertEqual(main(["plan", str(ROOT / "examples" / "booking.json")]), 0)
        self.assertEqual(main(["evaluate", str(ROOT / "examples" / "cases.json")]), 0)
        self.assertEqual(main(["discover", str(ROOT / "examples" / "booking.json")]), 0)

    def test_cli_missing_file_is_error_code_2(self):
        self.assertEqual(main(["plan", str(ROOT / "examples" / "nope.json")]), 2)


class AliasAndImportTests(unittest.TestCase):
    def test_aliases_connect_differently_named_types(self):
        catalog = Catalog.from_dict({
            "aliases": {"guest-id": "guest_id", "paymentToken": "payment_token"},
            "tools": [
                {"name": "book", "inputs": ["guest-id", "paymentToken"], "outputs": ["booking"]},
                {"name": "verify", "inputs": ["passport"], "outputs": ["guest_id"]},
                {"name": "tokenize", "inputs": ["card"], "outputs": ["payment_token"]},
            ],
        })
        result = plan(catalog, ["booking"], ["passport", "card"])
        self.assertTrue(result.complete)
        self.assertEqual(result.steps[-1], "book")

    def test_alias_goal_and_holdings_are_canonicalized(self):
        catalog = Catalog.from_dict({
            "aliases": {"guest-id": "guest_id"},
            "tools": [{"name": "verify", "inputs": ["passport"], "outputs": ["guest-id"]}],
        })
        run = discover(catalog, "verify", ["guest_id"], ["passport"], policy="frontier")
        self.assertTrue(run.completed)

    def test_alias_chains_and_self_alias_rejected(self):
        with self.assertRaises(ValueError):
            Catalog.from_dict({"aliases": {"a": "b", "b": "c"}, "tools": [{"name": "t"}]})
        with self.assertRaises(ValueError):
            Catalog.from_dict({"aliases": {"a": "a"}, "tools": [{"name": "t"}]})

    def test_mcp_import_maps_required_inputs_and_output_properties(self):
        catalog = Catalog.from_mcp_tools([
            {"name": "book_room", "description": "book",
             "inputSchema": {"type": "object", "required": ["room_id", "guest_id"],
                             "properties": {"room_id": {}, "guest_id": {}, "note": {}}},
             "outputSchema": {"type": "object", "properties": {"booking": {}}}},
            {"name": "search_rooms", "inputSchema": {"required": ["city"]},
             "outputSchema": {"properties": {"room_id": {}}}},
            {"name": "verify_guest", "inputSchema": {"required": ["passport"]},
             "outputSchema": {"properties": {"guest_id": {}}}},
        ])
        result = plan(catalog, ["booking"], ["city", "passport"])
        self.assertTrue(result.complete)
        self.assertEqual(result.steps[-1], "book_room")

    def test_mcp_tool_without_output_schema_still_provides_a_result(self):
        catalog = Catalog.from_mcp_tools([{"name": "ping", "inputSchema": {"required": []}}])
        result = plan(catalog, ["ping_result"], [])
        self.assertTrue(result.complete)
        self.assertEqual(result.steps, ["ping"])

    def test_mcp_import_rejects_bad_required(self):
        with self.assertRaises(ValueError):
            Catalog.from_mcp_tools([{"name": "x", "inputSchema": {"required": "city"}}])


def triage_catalog():
    return Catalog.from_dict({
        "aliases": {"guest-id": "guest_id"},
        "tools": [
            {"name": "search", "inputs": ["city"], "outputs": ["room_id"], "read_only": True, "cost": 2},
            {"name": "book", "inputs": ["room_id", "guest-id"], "outputs": ["booking"], "read_only": False},
            {"name": "cancel", "inputs": ["booking"], "outputs": ["receipt"], "read_only": False, "destructive": True},
            {"name": "mystery", "inputs": ["city"], "outputs": ["thing"]},
            {"name": "photos", "inputs": ["room_id"], "outputs": ["photos"], "read_only": True},
            {"name": "conflicted", "inputs": [], "outputs": ["x"], "read_only": True, "destructive": True},
        ],
    })


class CatalogListingTests(unittest.TestCase):
    def test_risk_classes_and_undeclared_is_unknown(self):
        catalog = triage_catalog()
        risks = {t.name: t.risk for t in catalog.tools}
        self.assertEqual(risks, {
            "search": "read", "book": "write", "cancel": "destructive",
            "mystery": "unknown", "photos": "read", "conflicted": "destructive",
        })

    def test_mcp_annotations_map_to_risk(self):
        catalog = Catalog.from_mcp_tools([
            {"name": "get", "annotations": {"readOnlyHint": True}},
            {"name": "delete", "annotations": {"readOnlyHint": False, "destructiveHint": True}},
            {"name": "plain"},
        ])
        self.assertEqual([t.risk for t in catalog.tools], ["read", "destructive", "unknown"])
        with self.assertRaises(ValueError):
            Catalog.from_mcp_tools([{"name": "x", "annotations": {"readOnlyHint": "yes"}}])
        with self.assertRaises(ValueError):
            Catalog.from_dict({"tools": [{"name": "x", "read_only": "yes"}]})

    def test_filters_combine_risk_and_required_inputs_with_alias(self):
        catalog = triage_catalog()
        self.assertEqual(list_tools(catalog, risk="read").names, ["photos", "search"])
        self.assertEqual(list_tools(catalog, requires="city").names, ["mystery", "search"])
        self.assertEqual(list_tools(catalog, requires=["guest-id", "room_id"]).names, ["book"])
        self.assertEqual(list_tools(catalog, risk="read", requires="city").names, ["search"])
        self.assertEqual(list_tools(catalog, risk="write", requires="city").total, 0)

    def test_pagination_walks_every_tool_once_and_terminates(self):
        catalog = triage_catalog()
        seen, cursor = [], None
        while True:
            page = list_tools(catalog, sort="risk", limit=2, cursor=cursor)
            self.assertEqual(page.total, 6)
            seen.extend(page.names)
            cursor = page.next_cursor
            if cursor is None:
                break
        self.assertEqual(seen, ["cancel", "conflicted", "mystery", "book", "photos", "search"])
        self.assertEqual(len(seen), len(set(seen)))

    def test_cursor_from_another_listing_is_rejected(self):
        catalog = triage_catalog()
        cursor = list_tools(catalog, limit=2).next_cursor
        with self.assertRaises(ValueError):
            list_tools(catalog, risk="read", limit=2, cursor=cursor)
        with self.assertRaises(ValueError):
            list_tools(catalog, sort="cost", limit=2, cursor=cursor)
        with self.assertRaises(ValueError):
            list_tools(catalog, limit=2, cursor="not-a-cursor")

    def test_stable_sorts_break_ties_by_name(self):
        catalog = triage_catalog()
        self.assertEqual(list_tools(catalog, sort="cost").names[0], "book")
        self.assertEqual(list_tools(catalog, sort="cost").names[-1], "search")
        self.assertEqual(list_tools(catalog, sort="inputs").names[0], "conflicted")
        self.assertEqual(list_tools(catalog, sort="inputs").names[-1], "book")

    def test_invalid_listing_arguments_rejected(self):
        catalog = triage_catalog()
        for kwargs in ({"risk": "safe"}, {"sort": "random"}, {"limit": 0}, {"limit": 101}, {"limit": True}):
            with self.assertRaises(ValueError):
                list_tools(catalog, **kwargs)

    def test_triage_report_groups_counts_and_review_queue(self):
        report = triage_report(triage_catalog())
        self.assertEqual(report.total, 6)
        self.assertEqual(report.counts, {"destructive": 2, "unknown": 1, "write": 1, "read": 2})
        self.assertEqual(report.groups["read"], ["photos", "search"])
        self.assertEqual(report.needs_review, ["cancel", "conflicted", "mystery"])
        self.assertEqual(report.as_dict()["counts"], report.counts)

    def test_cli_list_and_triage(self):
        case = str(ROOT / "examples" / "booking.json")
        self.assertEqual(main(["list", case, "--risk", "write"]), 0)
        self.assertEqual(main(["list", case, "--requires", "room_id", "--sort", "risk", "--limit", "2"]), 0)
        self.assertEqual(main(["triage", case]), 0)
        self.assertEqual(main(["list", case, "--limit", "0"]), 2)


def bundle_case():
    return {
        "goal": ["report"],
        "available": ["raw"],
        "budget": 4,
        "catalog": {"tools": [
            {"name": "make_report", "inputs": ["a", "b", "c"], "outputs": ["report"], "cost": 1},
            {"name": "bundle", "inputs": ["raw"], "outputs": ["a", "b", "c"], "cost": 3},
            {"name": "single_a", "inputs": ["raw"], "outputs": ["a"], "cost": 2},
            {"name": "single_b", "inputs": ["raw"], "outputs": ["b"], "cost": 2},
            {"name": "single_c", "inputs": ["raw"], "outputs": ["c"], "cost": 2},
        ]},
    }


class BudgetDiscoveryTests(unittest.TestCase):
    def test_coverage_per_cost_beats_cheapest_first_on_bundle(self):
        case = bundle_case()
        catalog = Catalog.from_dict(case["catalog"])
        run = discover_within_budget(catalog, case["goal"], 4, case["available"])
        self.assertEqual(run.selected, ("bundle",))
        self.assertEqual(run.covered, ("a", "b", "c"))
        self.assertEqual(run.uncovered, ())
        self.assertEqual(run.spent, 3.0)
        self.assertEqual(run.remaining, 1.0)
        self.assertTrue(run.fully_covered)
        self.assertEqual(run.coverage_rate, 1.0)
        baseline = discover_within_budget(
            catalog, case["goal"], 4, case["available"], policy="cheapest_first"
        )
        self.assertEqual(baseline.selected, ("single_a", "single_b"))
        self.assertEqual(baseline.covered, ("a", "b"))
        self.assertEqual(baseline.uncovered, ("c",))
        self.assertEqual(baseline.spent, 4.0)
        self.assertFalse(baseline.fully_covered)

    def test_ratio_tie_prefers_more_covered_then_name(self):
        catalog = Catalog.from_dict({"tools": [
            {"name": "make", "inputs": ["a", "b", "c"], "outputs": ["goal"], "cost": 1},
            {"name": "duo", "inputs": ["raw"], "outputs": ["a", "b"], "cost": 2},
            {"name": "solo", "inputs": ["raw"], "outputs": ["c"], "cost": 1},
        ]})
        run = discover_within_budget(catalog, ["goal"], 2, ["raw"])
        self.assertEqual(run.selected, ("duo",))
        self.assertEqual(run.covered, ("a", "b"))
        self.assertEqual(run.uncovered, ("c",))
        named = Catalog.from_dict({"tools": [
            {"name": "make", "inputs": ["a", "b"], "outputs": ["goal"], "cost": 1},
            {"name": "zeta", "inputs": ["raw"], "outputs": ["a"], "cost": 1},
            {"name": "alpha", "inputs": ["raw"], "outputs": ["b"], "cost": 1},
        ]})
        first = discover_within_budget(named, ["goal"], 1, ["raw"])
        second = discover_within_budget(named, ["goal"], 1, ["raw"])
        self.assertEqual(first.selected, ("alpha",))
        self.assertEqual(first, second)

    def test_budget_is_never_exceeded_and_zero_budget_selects_nothing(self):
        case = booking()
        catalog = Catalog.from_dict(case["catalog"])
        run = discover_within_budget(catalog, case["goal"], 3, case["available"])
        self.assertLessEqual(run.spent, 3)
        self.assertEqual(len(run.selected), 3)
        self.assertEqual(run.uncovered, ("guest_id",))
        for distractor in ("weather", "room_photos", "room_reviews", "translate"):
            self.assertNotIn(distractor, run.selected)
        zero = discover_within_budget(catalog, case["goal"], 0, case["available"])
        self.assertEqual(zero.selected, ())
        self.assertEqual(zero.spent, 0.0)
        self.assertEqual(
            zero.uncovered, ("guest_id", "passport_scan", "payment_token", "room_id")
        )
        self.assertEqual(zero.coverage_rate, 0.0)

    def test_invalid_budget_policy_and_goal_rejected(self):
        catalog = Catalog.from_dict(bundle_case()["catalog"])
        for bad in (-1, True, float("nan"), float("inf"), "4"):
            with self.assertRaises(ValueError):
                discover_within_budget(catalog, ["report"], bad, ["raw"])
        with self.assertRaises(ValueError):
            discover_within_budget(catalog, ["report"], 4, ["raw"], policy="random")
        with self.assertRaises(ValueError):
            discover_within_budget(catalog, [], 4, ["raw"])

    def test_alternative_provider_prunes_obsolete_prerequisite(self):
        # The canonical path to a runs through d. The bundle provides a and
        # b directly, so d is no longer a prerequisite once it is chosen
        # and must not stay uncovered or get selected for.
        catalog = Catalog.from_dict({"tools": [
            {"name": "make", "inputs": ["a", "b"], "outputs": ["goal"], "cost": 1},
            {"name": "provider_a", "inputs": ["d"], "outputs": ["a"], "cost": 1},
            {"name": "get_d", "inputs": ["raw"], "outputs": ["d"], "cost": 1},
            {"name": "provider_b", "inputs": ["raw"], "outputs": ["b"], "cost": 5},
            {"name": "bundle", "inputs": ["raw"], "outputs": ["a", "b"], "cost": 2},
        ]})
        run = discover_within_budget(catalog, ["goal"], 2, ["raw"])
        self.assertEqual(run.selected, ("bundle",))
        self.assertEqual(run.covered, ("a", "b"))
        self.assertEqual(run.uncovered, ())
        self.assertTrue(run.fully_covered)

    def test_chosen_provider_inputs_join_uncovered_until_covered(self):
        catalog = Catalog.from_dict({"tools": [
            {"name": "make", "inputs": ["x"], "outputs": ["goal"], "cost": 1},
            {"name": "pricey", "inputs": ["raw"], "outputs": ["x"], "cost": 100},
            {"name": "cheap", "inputs": ["y", "z"], "outputs": ["x"], "cost": 1},
            {"name": "get_y", "inputs": ["raw"], "outputs": ["y"], "cost": 1},
            {"name": "get_z", "inputs": ["raw"], "outputs": ["z"], "cost": 1},
        ]})
        tight = discover_within_budget(catalog, ["goal"], 1, ["raw"])
        self.assertEqual(tight.selected, ("cheap",))
        self.assertEqual(tight.covered, ("x",))
        self.assertEqual(tight.uncovered, ("y", "z"))
        full = discover_within_budget(catalog, ["goal"], 3, ["raw"])
        self.assertEqual(full.selected, ("cheap", "get_y", "get_z"))
        self.assertEqual(full.covered, ("x", "y", "z"))
        self.assertTrue(full.fully_covered)
        self.assertEqual(full.spent, 3.0)

    def test_goal_held_and_goal_without_provider(self):
        catalog = Catalog.from_dict(bundle_case()["catalog"])
        held = discover_within_budget(catalog, ["report"], 4, ["report"])
        self.assertEqual(held.selected, ())
        self.assertEqual(held.covered, ())
        self.assertEqual(held.uncovered, ())
        self.assertEqual(held.coverage_rate, 1.0)
        missing = discover_within_budget(catalog, ["nope"], 4, ["raw"])
        self.assertEqual(missing.selected, ())
        self.assertEqual(missing.uncovered, ("nope",))
        self.assertFalse(missing.fully_covered)

    def test_evaluate_budget_discovery_against_cheapest_first(self):
        booking_case = booking()
        booking_case["budget"] = 3
        summary = evaluate_budget_discovery([bundle_case(), booking_case])
        self.assertEqual(summary["coverage_per_cost"]["fully_covered"], 1)
        self.assertEqual(summary["cheapest_first"]["fully_covered"], 0)
        self.assertEqual(summary["coverage_per_cost"]["mean_covered"], 3.0)
        self.assertEqual(summary["cheapest_first"]["mean_covered"], 2.5)
        self.assertEqual(summary["coverage_per_cost"]["mean_spent"], 3.0)
        self.assertEqual(summary["cheapest_first"]["mean_spent"], 3.5)
        self.assertGreater(
            summary["coverage_per_cost"]["mean_coverage_rate"],
            summary["cheapest_first"]["mean_coverage_rate"],
        )
        with self.assertRaises(ValueError):
            evaluate_budget_discovery([])
        with self.assertRaises(ValueError):
            evaluate_budget_discovery([booking()])

    def test_as_dict_and_cli_budget(self):
        case = bundle_case()
        run = discover_within_budget(
            Catalog.from_dict(case["catalog"]), case["goal"], 4, case["available"]
        )
        self.assertEqual(run.as_dict()["selected"], ["bundle"])
        self.assertEqual(run.as_dict()["remaining"], 1.0)
        booking_path = str(ROOT / "examples" / "booking.json")
        self.assertEqual(main(["budget", booking_path, "--budget", "3"]), 0)
        self.assertEqual(main(["budget", booking_path, "--budget", "-1"]), 2)


if __name__ == "__main__":
    unittest.main()

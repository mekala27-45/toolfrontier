import json
import unittest
from pathlib import Path

from toolfrontier import Catalog, discover, evaluate, list_tools, plan, triage_report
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


if __name__ == "__main__":
    unittest.main()

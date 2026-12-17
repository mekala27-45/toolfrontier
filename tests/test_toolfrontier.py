import json
import unittest
from pathlib import Path

from toolfrontier import Catalog, discover, evaluate, plan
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


if __name__ == "__main__":
    unittest.main()

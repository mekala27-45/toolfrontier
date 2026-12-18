import unittest

from toolfrontier.plan_cost import plan_cost_report

CATALOG = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "delete_file", "description": "Delete a file"},
]


class PlanCostTests(unittest.TestCase):
    def test_cost_by_level_and_approval(self):
        report = plan_cost_report(
            {"steps": [{"tool": "read_file", "cost": 1},
                       {"tool": "delete_file", "cost": 5}]}, CATALOG)
        self.assertEqual(report.total_cost, 6)
        self.assertEqual(report.approval_steps, 1)
        self.assertAlmostEqual(report.approval_cost_share, 5 / 6)
        self.assertEqual(report.most_expensive.tool, "delete_file")

    def test_name_steps_default_cost_one(self):
        report = plan_cost_report({"steps": ["read_file", "read_file"]}, CATALOG)
        self.assertEqual(report.total_cost, 2)
        self.assertEqual(report.cost_by_level, {"low": 2.0})

    def test_unknown_tool_needs_approval(self):
        report = plan_cost_report({"steps": ["mystery"]}, CATALOG)
        self.assertEqual(report.steps[0].level, "unknown")
        self.assertTrue(report.steps[0].requires_approval)

    def test_empty_plan(self):
        report = plan_cost_report({"steps": []}, CATALOG)
        self.assertEqual(report.total_cost, 0)
        self.assertIsNone(report.most_expensive)
        self.assertIsNone(report.approval_cost_share)

    def test_negative_cost_rejected(self):
        with self.assertRaises(ValueError):
            plan_cost_report({"steps": [{"tool": "read_file", "cost": -1}]}, CATALOG)

    def test_markdown_names_levels(self):
        text = plan_cost_report({"steps": ["read_file"]}, CATALOG).to_markdown()
        self.assertIn("low: 1", text)


if __name__ == "__main__":
    unittest.main()

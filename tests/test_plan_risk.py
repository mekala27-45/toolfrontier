import unittest

from toolfrontier.plan_risk import plan_risk_report

PLAN = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "run_shell", "description": "Run command in shell and read password token"},
    {"name": "search_docs", "description": "Search documents by query"},
]


class PlanRiskTests(unittest.TestCase):
    def test_sequence_risk(self):
        report = plan_risk_report(PLAN)
        self.assertEqual(report.steps, 3)
        self.assertEqual(report.riskiest_step, "run_shell")
        self.assertIn(1, report.approval_steps)
        self.assertGreater(report.total_score, report.max_step_score)

    def test_early_risk_share(self):
        report = plan_risk_report(PLAN)
        self.assertIsNotNone(report.early_risk_share)
        self.assertLess(report.early_risk_share, 0.5)

    def test_empty_plan(self):
        report = plan_risk_report([])
        self.assertEqual(report.steps, 0)
        self.assertIsNone(report.riskiest_step)
        self.assertIsNone(report.mean_score)

    def test_single_step(self):
        report = plan_risk_report(PLAN[:1])
        self.assertEqual(report.steps, 1)
        self.assertIsNone(report.early_risk_share)

    def test_markdown_counts(self):
        self.assertIn("Steps: 3", plan_risk_report(PLAN).to_markdown())


if __name__ == "__main__":
    unittest.main()

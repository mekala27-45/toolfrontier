import unittest

from toolfrontier.risk_distribution import risk_distribution_report

CATALOG = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "run_shell", "description": "Run command in shell and read password token"},
    {"name": "delete_file", "description": "Delete a file"},
]


class RiskDistributionTests(unittest.TestCase):
    def test_levels_and_threshold(self):
        report = risk_distribution_report(CATALOG, threshold=40)
        self.assertEqual(report.total_tools, 3)
        self.assertIn("run_shell", report.above_threshold)
        self.assertNotIn("read_file", report.above_threshold)

    def test_median_present(self):
        report = risk_distribution_report(CATALOG)
        self.assertIsNotNone(report.median_score)
        self.assertIsNotNone(report.p90_score)

    def test_above_share(self):
        report = risk_distribution_report(CATALOG, threshold=40)
        self.assertAlmostEqual(
            report.above_share, len(report.above_threshold) / 3)

    def test_empty_catalog(self):
        report = risk_distribution_report([])
        self.assertEqual(report.total_tools, 0)
        self.assertIsNone(report.above_share)

    def test_markdown_counts(self):
        self.assertIn("Tools: 3", risk_distribution_report(CATALOG).to_markdown())


if __name__ == "__main__":
    unittest.main()

import unittest

from toolfrontier.catalog_churn import catalog_churn_report

BEFORE = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "search_docs", "description": "Search documents by query"},
]
AFTER = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "run_shell", "description": "Run command in shell"},
]


class CatalogChurnTests(unittest.TestCase):
    def test_turnover_named(self):
        report = catalog_churn_report(BEFORE, AFTER)
        self.assertEqual(report.added, ("run_shell",))
        self.assertEqual(report.removed, ("search_docs",))
        self.assertEqual(report.kept, 1)

    def test_risk_mass_grows(self):
        report = catalog_churn_report(BEFORE, AFTER)
        self.assertGreater(report.risk_after, report.risk_before)
        self.assertIn("shell_exec", report.capabilities_gained)

    def test_churn_share(self):
        self.assertAlmostEqual(catalog_churn_report(BEFORE, AFTER).churn_share, 1.0)

    def test_identical_catalogs(self):
        report = catalog_churn_report(BEFORE, BEFORE)
        self.assertEqual(report.added, ())
        self.assertEqual(report.churn_share, 0.0)

    def test_empty_catalogs(self):
        report = catalog_churn_report([], [])
        self.assertIsNone(report.churn_share)


if __name__ == "__main__":
    unittest.main()

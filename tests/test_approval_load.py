import unittest

from toolfrontier.approval_load import approval_load_report

CATALOG = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "run_shell", "description": "Run command in shell and read password token"},
    {"name": "search_docs", "description": "Search documents by query"},
]


class ApprovalLoadTests(unittest.TestCase):
    def test_load_shape(self):
        report = approval_load_report(CATALOG)
        self.assertEqual(report.total_tools, 3)
        self.assertIn("run_shell", report.requiring_approval)
        self.assertNotIn("read_file", report.requiring_approval)

    def test_approval_share(self):
        report = approval_load_report(CATALOG)
        self.assertAlmostEqual(
            report.approval_share, len(report.requiring_approval) / 3)

    def test_drivers_counted(self):
        report = approval_load_report(CATALOG)
        self.assertGreaterEqual(report.drivers.get("shell_exec", 0), 1)
        self.assertIsNotNone(report.top_driver)

    def test_empty_catalog(self):
        report = approval_load_report([])
        self.assertEqual(report.total_tools, 0)
        self.assertIsNone(report.approval_share)

    def test_markdown_counts(self):
        self.assertIn("Tools: 3", approval_load_report(CATALOG).to_markdown())


if __name__ == "__main__":
    unittest.main()

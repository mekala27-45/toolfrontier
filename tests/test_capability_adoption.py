import unittest

from toolfrontier.capability_adoption import capability_adoption_report

CATALOG = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "run_shell", "description": "Run command in shell and read password token"},
    {"name": "delete_file", "description": "Delete a file"},
    {"name": "fetch_url", "description": "Fetch a web page over network"},
]


class CapabilityAdoptionTests(unittest.TestCase):
    def test_adoption_counts(self):
        report = capability_adoption_report(CATALOG)
        self.assertEqual(report.total_tools, 4)
        self.assertGreaterEqual(report.adoption.get("file_read", 0), 1)

    def test_stacked_tool_named(self):
        report = capability_adoption_report(CATALOG)
        stacked = dict(report.stacked_tools)
        self.assertIn("run_shell", stacked)
        self.assertGreaterEqual(stacked["run_shell"], 2)

    def test_share_math(self):
        report = capability_adoption_report(CATALOG)
        share = report.share("file_read")
        self.assertAlmostEqual(share, report.adoption["file_read"] / 4)

    def test_empty_catalog(self):
        report = capability_adoption_report([])
        self.assertEqual(report.total_tools, 0)
        self.assertIsNone(report.most_common)

    def test_markdown_counts(self):
        self.assertIn("Tools: 4", capability_adoption_report(CATALOG).to_markdown())


if __name__ == "__main__":
    unittest.main()

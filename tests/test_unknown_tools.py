import unittest

from toolfrontier.unknown_tools import unknown_tool_report

CATALOG = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "frobnicate", "description": "Frobnicate the widget gently"},
    {"name": "search_docs", "description": "Search documents by query"},
]


class UnknownToolTests(unittest.TestCase):
    def test_unknown_named(self):
        report = unknown_tool_report(CATALOG)
        self.assertEqual(report.total_tools, 3)
        self.assertIn("frobnicate", report.unknown_tools)

    def test_unknown_share(self):
        report = unknown_tool_report(CATALOG)
        self.assertAlmostEqual(
            report.unknown_share, len(report.unknown_tools) / 3)

    def test_known_levels_counted(self):
        report = unknown_tool_report(CATALOG)
        self.assertEqual(sum(report.known_levels.values()),
                         3 - len(report.unknown_tools))

    def test_empty_catalog(self):
        report = unknown_tool_report([])
        self.assertEqual(report.total_tools, 0)
        self.assertIsNone(report.unknown_share)

    def test_markdown_counts(self):
        self.assertIn("Tools: 3", unknown_tool_report(CATALOG).to_markdown())


if __name__ == "__main__":
    unittest.main()

import unittest

from toolfrontier.alias_report import alias_report

CATALOG = [{"name": "read_file"}, {"name": "search_docs"}]
ALIASES = {
    "read": "read_file",
    "find": "read_file",
    "gone": "deleted_tool",
    "reader": "read",
    "search_docs": "read_file",
}


class AliasReportTests(unittest.TestCase):
    def test_problems_named(self):
        report = alias_report(ALIASES, CATALOG)
        self.assertEqual(report.dangling, ("gone",))
        self.assertEqual(report.chains, ("reader",))
        self.assertEqual(report.shadowing, ("search_docs",))
        self.assertFalse(report.healthy)

    def test_healthy_aliases(self):
        report = alias_report({"read": "read_file"}, CATALOG)
        self.assertTrue(report.healthy)
        self.assertEqual(report.targets, {"read_file": 1})

    def test_string_catalog(self):
        report = alias_report({"read": "read_file"}, ["read_file"])
        self.assertTrue(report.healthy)

    def test_no_aliases(self):
        report = alias_report({}, CATALOG)
        self.assertEqual(report.aliases, 0)
        self.assertTrue(report.healthy)

    def test_markdown_counts(self):
        self.assertIn("Dangling: 1", alias_report(ALIASES, CATALOG).to_markdown())


if __name__ == "__main__":
    unittest.main()

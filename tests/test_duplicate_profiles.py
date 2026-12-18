import unittest

from toolfrontier.duplicate_profiles import duplicate_profile_report

CATALOG = [
    {"name": "read_file", "description": "Read a file from disk"},
    {"name": "read-file", "description": "Read a file from disk"},
    {"name": "delete_file", "description": "Delete a file"},
    {"name": "search_docs", "description": "Search documents by query"},
]


class DuplicateProfileTests(unittest.TestCase):
    def test_duplicate_group_named(self):
        report = duplicate_profile_report(CATALOG)
        self.assertEqual(report.total_tools, 4)
        self.assertEqual(len(report.groups), 1)
        self.assertEqual(set(report.groups[0].tools), {"read_file", "read-file"})

    def test_name_collision_after_normalizing(self):
        report = duplicate_profile_report(CATALOG)
        self.assertIn("readfile", report.name_collisions)

    def test_distinct_catalog_has_no_groups(self):
        report = duplicate_profile_report(CATALOG[2:])
        self.assertEqual(report.groups, ())

    def test_empty_catalog(self):
        report = duplicate_profile_report([])
        self.assertEqual(report.total_tools, 0)
        self.assertEqual(report.duplicated_tools, 0)

    def test_markdown_counts(self):
        self.assertIn("Duplicate groups: 1",
                      duplicate_profile_report(CATALOG).to_markdown())


if __name__ == "__main__":
    unittest.main()

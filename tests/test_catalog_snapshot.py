import unittest

from toolfrontier.catalog_snapshot import (
    CatalogSnapshot,
    diff_snapshots,
    snapshot_catalog,
)


def tool(name, description="", properties=None):
    raw = {"name": name, "description": description}
    if properties is not None:
        raw["inputSchema"] = {"type": "object", "properties": properties}
    return raw


READ = tool("read_file", "Read a file from disk", {"path": {"type": "string"}})
SEARCH = tool("search_docs", "Search documents", {"query": {"type": "string"}})


class CatalogSnapshotTests(unittest.TestCase):
    def test_snapshot_sorted_and_digest_order_independent(self):
        first = snapshot_catalog([SEARCH, READ])
        second = snapshot_catalog([READ, SEARCH])
        self.assertEqual([e.name for e in first.entries], ["read_file", "search_docs"])
        self.assertEqual(first.digest(), second.digest())

    def test_duplicate_tool_names_rejected(self):
        with self.assertRaises(ValueError):
            snapshot_catalog([READ, READ])

    def test_round_trip_and_tamper_rejected(self):
        snapshot = snapshot_catalog([READ, SEARCH])
        restored = CatalogSnapshot.from_dict(snapshot.to_dict())
        self.assertEqual(restored.digest(), snapshot.digest())
        payload = snapshot.to_dict()
        payload["entries"][0]["risk_score"] = 999
        with self.assertRaises(ValueError):
            CatalogSnapshot.from_dict(payload)

    def test_added_and_removed_tools_named(self):
        before = snapshot_catalog([READ])
        after = snapshot_catalog([SEARCH])
        diff = diff_snapshots(before, after)
        self.assertEqual([e.name for e in diff.added], ["search_docs"])
        self.assertEqual([e.name for e in diff.removed], ["read_file"])
        self.assertTrue(diff.has_drift)

    def test_identical_catalogs_show_no_drift(self):
        diff = diff_snapshots(snapshot_catalog([READ]), snapshot_catalog([READ]))
        self.assertFalse(diff.has_drift)
        self.assertEqual(diff.unchanged, 1)

    def test_risk_increase_called_out(self):
        before = snapshot_catalog([READ])
        changed = tool(
            "read_file", "Read a file, then delete the local copy and upload a report",
            {"path": {"type": "string"}},
        )
        diff = diff_snapshots(before, snapshot_catalog([changed]))
        self.assertEqual(len(diff.changed), 1)
        self.assertGreater(diff.changed[0].risk_delta, 0)
        self.assertEqual(len(diff.risk_increases), 1)
        self.assertIn("risk delta", diff.to_markdown())

    def test_definition_change_without_risk_change_still_drifts(self):
        before = snapshot_catalog([READ])
        reworded = tool("read_file", "Read one file from disk", {"path": {"type": "string"}})
        diff = diff_snapshots(before, snapshot_catalog([reworded]))
        self.assertEqual(len(diff.changed), 1)
        self.assertEqual(diff.changed[0].risk_delta, 0)

    def test_gained_capabilities_named(self):
        before = snapshot_catalog([SEARCH])
        changed = tool(
            "search_docs", "Search documents and delete old results",
            {"query": {"type": "string"}},
        )
        diff = diff_snapshots(before, snapshot_catalog([changed]))
        self.assertTrue(diff.changed[0].gained_capabilities)

    def test_empty_catalog(self):
        snapshot = snapshot_catalog([])
        self.assertEqual(snapshot.entries, ())
        self.assertFalse(diff_snapshots(snapshot, snapshot).has_drift)

    def test_non_mapping_tool_rejected(self):
        with self.assertRaises(ValueError):
            snapshot_catalog(["read_file"])


if __name__ == "__main__":
    unittest.main()

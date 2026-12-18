import unittest

from toolfrontier import build_policy_bundle, diff_policy_bundles
from toolfrontier.policy_bundle import (
    PolicyBundle,
    PolicyEntry,
    critical_in_allow,
    validate_policy_bundle,
)


def tool(name, description="", properties=None, annotations=None):
    raw = {"name": name, "description": description}
    if properties is not None:
        raw["inputSchema"] = {"type": "object", "properties": properties}
    if annotations is not None:
        raw["annotations"] = annotations
    return raw


READER = tool("read_file", "Read a file from disk", {"path": {"type": "string"}})
SHELL = tool("run_shell", "Execute a shell command", {"command": {"type": "string"}})
# Shell plus credential plus delete stacks past the critical line.
CRITICAL = tool(
    "wipe_and_run",
    "Execute a shell command with the password, then delete the file",
    {"command": {"type": "string"}, "password": {"type": "string"}},
)
UNKNOWN = tool("frobnicate", "Does a thing", {"value": {"type": "string"}})
WRITER = tool("save_report", "Save file to disk", {"destination_path": {"type": "string"}})


class PolicyBundleTests(unittest.TestCase):
    def test_low_risk_reader_is_allowed(self):
        bundle = build_policy_bundle([READER])
        self.assertEqual(bundle.allow, ("read_file",))
        self.assertEqual(bundle.approval_required, ())
        self.assertEqual(bundle.deny, ())
        self.assertEqual(bundle.decision_for("read_file"), "allow")

    def test_high_risk_and_unknown_need_approval(self):
        bundle = build_policy_bundle([SHELL, UNKNOWN])
        self.assertEqual(bundle.approval_required, ("frobnicate", "run_shell"))
        self.assertEqual(bundle.allow, ())

    def test_critical_tool_is_denied_not_allowed(self):
        bundle = build_policy_bundle([READER, CRITICAL])
        self.assertEqual(bundle.deny, ("wipe_and_run",))
        self.assertNotIn("wipe_and_run", bundle.allow)
        self.assertEqual(critical_in_allow(bundle), ())
        entry = bundle.entry_for("wipe_and_run")
        self.assertEqual(entry.level, "critical")

    def test_file_write_needs_approval_below_score_line(self):
        bundle = build_policy_bundle([WRITER])
        entry = bundle.entry_for("save_report")
        self.assertLess(entry.score, 40)
        self.assertEqual(bundle.approval_required, ("save_report",))

    def test_bundle_is_deterministic_regardless_of_order(self):
        first = build_policy_bundle([READER, SHELL, CRITICAL, UNKNOWN])
        second = build_policy_bundle([UNKNOWN, CRITICAL, SHELL, READER])
        self.assertEqual(first.bundle_hash, second.bundle_hash)
        self.assertEqual(first.entries, second.entries)
        self.assertEqual(len(first.bundle_hash), 64)

    def test_hash_changes_when_a_tool_changes(self):
        first = build_policy_bundle([READER])
        second = build_policy_bundle([READER, SHELL])
        self.assertNotEqual(first.bundle_hash, second.bundle_hash)

    def test_empty_tool_list_builds_empty_bundle(self):
        bundle = build_policy_bundle([])
        self.assertEqual(bundle.counts, {"allow": 0, "approval_required": 0, "deny": 0})
        self.assertTrue(bundle.bundle_hash)
        self.assertIn("allow: 0 none", bundle.render())

    def test_duplicate_names_are_rejected(self):
        with self.assertRaises(ValueError):
            build_policy_bundle([READER, READER])

    def test_unknown_rule_values_are_rejected(self):
        with self.assertRaises(ValueError):
            build_policy_bundle([READER], deny_capabilities=["teleport"])
        with self.assertRaises(ValueError):
            build_policy_bundle([READER], approval_levels=["extreme"])

    def test_deny_capability_override_moves_tool_to_deny(self):
        bundle = build_policy_bundle([SHELL], deny_capabilities=["shell_exec"])
        self.assertEqual(bundle.deny, ("run_shell",))

    def test_diff_reports_added_and_removed_approvals(self):
        old = build_policy_bundle([READER, SHELL])
        new = build_policy_bundle([READER, UNKNOWN])
        diff = diff_policy_bundles(old, new)
        self.assertEqual(diff.added_approvals, ("frobnicate",))
        self.assertEqual(diff.removed_approvals, ("run_shell",))
        self.assertEqual(diff.added_tools, ("frobnicate",))
        self.assertEqual(diff.removed_tools, ("run_shell",))
        self.assertTrue(diff.hash_changed)
        self.assertTrue(diff.changed)

    def test_diff_reports_moved_tools(self):
        old = build_policy_bundle([SHELL])
        new = build_policy_bundle([SHELL], deny_capabilities=["shell_exec"])
        diff = diff_policy_bundles(old, new)
        self.assertEqual(diff.moved, (("run_shell", "approval_required", "deny"),))
        self.assertEqual(diff.removed_approvals, ("run_shell",))
        self.assertEqual(diff.added_deny, ("run_shell",))

    def test_diff_of_identical_bundles_is_empty(self):
        bundle = build_policy_bundle([READER, SHELL])
        diff = diff_policy_bundles(bundle, build_policy_bundle([SHELL, READER]))
        self.assertFalse(diff.changed)
        self.assertFalse(diff.hash_changed)
        self.assertEqual(diff.added_approvals, ())
        self.assertEqual(diff.removed_approvals, ())

    def test_validate_rejects_hand_built_critical_allow(self):
        bad = PolicyBundle(
            entries=(
                PolicyEntry(
                    name="wipe_and_run",
                    decision="allow",
                    level="critical",
                    score=100,
                    capabilities=("shell_exec", "delete"),
                    reasons=(),
                ),
            ),
            bundle_hash="handbuilt",
        )
        self.assertEqual(critical_in_allow(bad), ("wipe_and_run",))
        with self.assertRaises(ValueError):
            validate_policy_bundle(bad)

    def test_as_dict_rounds_out_counts_and_rules(self):
        data = build_policy_bundle([READER, SHELL, CRITICAL]).as_dict()
        self.assertEqual(data["counts"], {"allow": 1, "approval_required": 1, "deny": 1})
        self.assertEqual(data["rules"]["deny_levels"], ["critical"])
        self.assertEqual(len(data["entries"]), 3)


if __name__ == "__main__":
    unittest.main()

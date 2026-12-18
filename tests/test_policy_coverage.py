import unittest

from toolfrontier.policy_coverage import policy_coverage


def entry(name, decision, level, capabilities=(), unknown=False):
    return {"name": name, "decision": decision, "level": level,
            "capabilities": list(capabilities), "unknown": unknown}


BUNDLE = {"entries": [
    entry("read_file", "allow", "low", ["file_read"]),
    entry("search", "allow", "low", ["network"]),
    entry("upload", "approval_required", "high", ["file_write"]),
    entry("shell", "deny", "critical", ["shell_exec"]),
]}


class PolicyCoverageTests(unittest.TestCase):
    def test_matrix_counts(self):
        report = policy_coverage(BUNDLE)
        self.assertEqual(report.total, 4)
        self.assertEqual(report.matrix["allow"]["total"], 2)
        self.assertEqual(report.matrix["deny"]["critical"], 1)
        self.assertEqual(report.approval_share, 0.25)
        self.assertEqual(report.violations, ())

    def test_high_risk_allow_is_violation(self):
        bundle = {"entries": [entry("upload", "allow", "high", ["file_write"])]}
        report = policy_coverage(bundle)
        self.assertEqual(len(report.violations), 1)
        self.assertIn("upload", report.violations[0])

    def test_unknown_allow_is_violation(self):
        bundle = {"entries": [entry("mystery", "allow", "unknown", unknown=True)]}
        self.assertEqual(len(policy_coverage(bundle).violations), 1)

    def test_capability_counts_by_decision(self):
        report = policy_coverage(BUNDLE)
        self.assertEqual(
            report.capability_by_decision["approval_required"]["file_write"], 1)

    def test_unknown_decision_named(self):
        bundle = {"entries": [entry("x", "maybe", "low")]}
        report = policy_coverage(bundle)
        self.assertIn("unknown decision", report.violations[0])

    def test_empty_bundle(self):
        report = policy_coverage({"entries": []})
        self.assertEqual(report.total, 0)
        self.assertIsNone(report.approval_share)

    def test_markdown_lists_decisions(self):
        self.assertIn("approval_required: 1", policy_coverage(BUNDLE).to_markdown())


if __name__ == "__main__":
    unittest.main()

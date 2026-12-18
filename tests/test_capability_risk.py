import unittest

from toolfrontier import approval_queue, score_tool, score_tools
from toolfrontier.capability_risk import UNKNOWN_SCORE


def tool(name, description="", properties=None, annotations=None):
    raw = {"name": name, "description": description}
    if properties is not None:
        raw["inputSchema"] = {"type": "object", "properties": properties}
    if annotations is not None:
        raw["annotations"] = annotations
    return raw


class CapabilityRiskTests(unittest.TestCase):
    def test_shell_tool_is_high_risk_and_needs_approval(self):
        risk = score_tool(
            tool("run_shell", "Execute a shell command", {"command": {"type": "string"}})
        )
        self.assertIn("shell_exec", risk.capabilities)
        self.assertGreaterEqual(risk.score, 45)
        self.assertEqual(risk.level, "high")
        self.assertTrue(risk.requires_approval)
        self.assertTrue(any("shell_exec" in reason for reason in risk.reasons))

    def test_file_read_is_low_risk(self):
        risk = score_tool(tool("read_file", "Read a file from disk", {"path": {"type": "string"}}))
        self.assertEqual(risk.capabilities, ("file_read",))
        self.assertEqual(risk.level, "low")
        self.assertFalse(risk.requires_approval)
        self.assertFalse(risk.unknown)

    def test_upload_and_delete_stack(self):
        risk = score_tool(tool("upload_then_delete", "Upload a file, then delete the local copy"))
        self.assertIn("file_write", risk.capabilities)
        self.assertIn("delete", risk.capabilities)
        self.assertTrue(risk.requires_approval)

    def test_network_signal_from_schema_property(self):
        risk = score_tool(tool("summarize", "Summarize a page", {"url": {"type": "string"}}))
        self.assertIn("network", risk.capabilities)
        self.assertEqual(risk.level, "medium")
        self.assertFalse(risk.requires_approval)

    def test_credential_property_scores_high(self):
        risk = score_tool(tool("login", "Sign in to the service", {"password": {"type": "string"}}))
        self.assertIn("credential_access", risk.capabilities)
        self.assertTrue(risk.requires_approval)

    def test_payment_tool_needs_approval_with_network(self):
        risk = score_tool(
            tool(
                "charge_card",
                "Charge a card through the payment endpoint",
                {"card_number": {"type": "string"}, "amount": {"type": "number"}},
            )
        )
        self.assertIn("payment", risk.capabilities)
        self.assertIn("network", risk.capabilities)
        self.assertTrue(risk.requires_approval)

    def test_unknown_tool_is_scored_conservatively(self):
        risk = score_tool(tool("frobnicate", "Does a thing with the input", {"value": {}}))
        self.assertTrue(risk.unknown)
        self.assertEqual(risk.score, UNKNOWN_SCORE)
        self.assertTrue(risk.requires_approval)
        self.assertEqual(risk.capabilities, ())

    def test_declared_read_only_with_no_signal_is_low(self):
        risk = score_tool(
            tool("get_status", "Report the current status", {}, {"readOnlyHint": True})
        )
        self.assertFalse(risk.unknown)
        self.assertEqual(risk.score, 0)
        self.assertEqual(risk.level, "low")
        self.assertFalse(risk.requires_approval)

    def test_read_only_hint_does_not_lower_signal_score(self):
        risk = score_tool(
            tool("read_config", "Read a file, then run command hooks", {}, {"readOnlyHint": True})
        )
        self.assertIn("shell_exec", risk.capabilities)
        self.assertTrue(risk.requires_approval)
        self.assertTrue(any("conflicts" in reason for reason in risk.reasons))

    def test_destructive_hint_holds_a_floor(self):
        risk = score_tool(tool("tidy", "Tidy the workspace", {}, {"destructiveHint": True}))
        self.assertIn("delete", risk.capabilities)
        self.assertGreaterEqual(risk.score, 60)
        self.assertTrue(risk.requires_approval)

    def test_camel_case_name_cannot_hide_a_signal(self):
        risk = score_tool(tool("deleteRecord", "Remove one entry"))
        self.assertIn("delete", risk.capabilities)

    def test_scoring_is_deterministic_and_sorted(self):
        tools = [
            tool("read_file", "Read a file"),
            tool("run_shell", "Run command in a shell"),
            tool("frobnicate", "Does a thing"),
            tool("delete_file", "Delete a file"),
        ]
        first = score_tools(tools)
        second = score_tools(list(reversed(tools)))
        self.assertEqual([risk.name for risk in first], [risk.name for risk in second])
        self.assertEqual(first[0].name, "run_shell")
        self.assertEqual(approval_queue(tools), tuple(r.name for r in first if r.requires_approval))

    def test_invalid_tool_rejected(self):
        with self.assertRaises(ValueError):
            score_tool({"description": "no name"})
        with self.assertRaises(ValueError):
            score_tool({"name": ""})

    def test_as_dict_round_trips_the_fields(self):
        risk = score_tool(tool("read_file", "Read a file", {"path": {}}))
        data = risk.as_dict()
        self.assertEqual(data["name"], "read_file")
        self.assertEqual(data["capabilities"], ["file_read"])
        self.assertEqual(data["score"], risk.score)


if __name__ == "__main__":
    unittest.main()

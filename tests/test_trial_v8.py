import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


class Trial(unittest.TestCase):
    def setUp(self):
        from v8 import trial

        self.t = trial

    def test_no_overage_or_opaque_allowance(self):
        q = {
            "ordinaryUsageAllowed": True,
            "rateLimits": {
                "primary": {"usedPercent": 40},
                "planType": "prolite",
                "credits": {"hasCredits": False, "unlimited": False},
            },
        }
        self.assertTrue(self.t.covered(q))
        for v in (
            {},
            {"ordinaryUsageAllowed": False},
            {"rateLimits": {}},
            {"rateLimits": dict(q["rateLimits"], primary={"usedPercent": 91})},
            {"rateLimits": dict(q["rateLimits"], credits={"hasCredits": True})},
        ):
            self.assertFalse(self.t.covered(v if not v else dict(q, **v)))

    def test_disallow_tool_use_and_model_changes(self):
        normal = [
            {"type": "thread.started", "thread_id": "fake"},
            {"type": "turn.started"},
            {
                "type": "item.completed",
                "item": {
                    "type": "agent_message",
                    "text": "function solve(x){return x}",
                },
            },
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 17,
                    "output_tokens": 50,
                    "cached_input_tokens": 2,
                },
            },
        ]
        self.assertEqual(self.t.parse(normal)["tokens"], 67)
        for x in (
            {"type": "item.completed", "item": {"type": "command_execution"}},
            {"type": "turn.started"},
            {"type": "model.rerouted"},
            {"type": "error"},
        ):
            with self.assertRaises(ValueError):
                self.t.parse(normal[:2] + [x] + normal[2:])
        with self.assertRaises(ValueError):
            self.t.parse(normal[:-1])

    def test_missing_is_not_a_failure_and_comparisons_require_pairing(self):
        result = self.t.summarize(
            {"one": "eda", "two": "fab"},
            {
                "OpenAI": {"one": {"delivered": True}, "two": {"delivered": False}},
                "Kimi": {"one": {"delivered": False}},
            },
        )
        self.assertEqual(result["by_provider"]["OpenAI"]["passed"], 1)
        self.assertIsNone(result["by_provider"]["Google"]["passed"])
        self.assertEqual(result["by_provider"]["Kimi"]["missing"], 1)
        self.assertEqual(result["pairs"], [])
        self.assertFalse(result["rankable"])

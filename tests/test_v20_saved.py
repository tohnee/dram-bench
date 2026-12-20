"""Archived observations may never fill the independent trial."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import v20_saved as side
from v20.source import load


class SavedChecks(unittest.TestCase):
    def setUp(self):
        self.rows = load(side.LEDGER)["records"]

    def test_archived_controls(self):
        self.assertEqual(
            side.verify(), {"archived_shared_prompts": 42, "rankable": False}
        )
        r = side.report(self.rows)
        self.assertFalse(r["subscription_only_proven"])
        self.assertFalse(r["equal_output_limits"])
        self.assertEqual(r["new_model_calls"], 0)
        for group, n in {
            "qa": 10,
            "code": 16,
            "chipbench": 13,
            "rtllm": 2,
            "silicon": 1,
            "all_code": 32,
        }.items():
            item = r["groups"][group]
            self.assertEqual(item["planned"], n)
            for result in item["all_attempts"].values():
                self.assertEqual(n, sum(result["statuses"].values()))
            for valid in item["complete_cases"].values():
                self.assertEqual(valid["deliverable"], item["three_decisions"])

    def test_cannot_hide_missing_results(self):
        truncated = self.rows.copy()
        truncated.pop(next(iter(truncated)))
        with self.assertRaises(ValueError):
            side.report(truncated)
        for m, status in [("kimi", "timeout"), ("deepseek", "incomplete")]:
            changed = copy.deepcopy(self.rows)
            r = next(row[m] for row in changed.values() if row[m]["state"] == status)
            r["score"] = {"status": "verdict", "passed": True}
            with self.assertRaises(ValueError):
                side.report(changed)

    def test_rejects_over_budget_or_mixed_models(self):
        for vendor, edit in [
            ("kimi", {"reply_model": "k3"}),
            ("deepseek", {"output_cap": 999999}),
            ("astra", {"tokens": 64001}),
            ("deepseek", {"seconds": 241}),
            ("kimi", {"text": "private"}),
        ]:
            changed = copy.deepcopy(self.rows)
            row = next(
                row[vendor] for row in changed.values() if row[vendor]["state"] == "ok"
            )
            row.update(edit)
            with self.assertRaises(ValueError):
                side.report(changed)

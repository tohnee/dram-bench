"""Verify the portable ledger without any network, external EDA tool or token."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v20 import audit, boundary
from v20 import source as s


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = audit.index()
        cls.controls = audit.lines(s.OUT / "controls.jsonl")
        cls.models = audit.lines(s.OUT / "models.jsonl")

    def test_portable(self):
        self.assertEqual(
            audit.verify(),
            {
                "verified": True,
                "records": 1264,
                "rankable": False,
                "enterprise": "pending",
            },
        )
        summary = s.load(s.OUT / "summary.json")
        self.assertEqual(
            summary["models"]["lanes"]["chipbench"]["by_model"][s.MODELS[0]][
                "name_groups"
            ]["observed"],
            49,
        )
        self.assertIsNone(summary["field"]["denominators"]["HBM4"])
        self.assertIsNone(summary["layers"]["aggregate_score"])
        for group in summary["models"]["lanes"].values():
            self.assertEqual(group["matched"], [])
            for absent in s.MODELS[1:]:
                self.assertIsNone(group["by_model"][absent]["passed"])
                self.assertIsNone(group["by_model"][absent]["mean_bleu2"])

    def test_unpublishable(self):
        for r in self.controls + self.models:
            self.assertFalse(
                {
                    "text",
                    "detail",
                    "quota",
                    "api_key",
                    "_analysis",
                    "files",
                    "context",
                    "instructions",
                    "path",
                    "stderr",
                }
                & r.keys()
            )
        for p in s.OUT.glob("*json*"):
            text = p.read_text()
            for banned in ("/Users/", "/private/tmp/", "Bearer ", "OPENAI_API_KEY"):
                self.assertNotIn(banned, text)

    def test_controls_reject_substitution(self):
        for rows in (self.controls[:-1], self.controls[1:] + self.controls[1:2]):
            with self.assertRaises(ValueError):
                audit.control_summary(rows, self.index)
        for kind, changes in [
            ("code", {"answers_preflight": False}),
            ("rtllm", {"passed": False}),
            ("chipbench", {"upstream_code": "R"}),
            ("qa", {"value": 0.3}),
            ("silicon", {"status": "forged"}),
        ]:
            k = next(
                i
                for i, r in enumerate(self.controls)
                if self.index[r["id"]]["kind"] == kind
            )
            rows = self.controls.copy()
            rows[k] = rows[k] | changes
            with self.assertRaises(ValueError):
                audit.control_summary(rows, self.index)

    def test_wrong_model_input(self):
        r = next(
            r
            for r in self.models
            if not r.get("independent_smoke") and r.get("submitted")
        )
        for updates in (
            {"input": "1" * 64},
            {"protocol": "abc"},
            {"tokens": 64001},
            {"seconds": 241},
        ):
            with self.assertRaises(ValueError):
                audit.model_summary([r | updates], self.index)
        with self.assertRaises(ValueError):
            audit.model_summary([r, r], self.index)

    def test_second_silicon_run(self):
        rows = s.load(s.OUT / "si-repeat.json")
        self.assertEqual(audit.silicon_replay(rows, self.models)["replayed"], 13)
        with self.assertRaises(ValueError):
            audit.silicon_replay(rows[1:], self.models)
        with self.assertRaises(ValueError):
            audit.silicon_replay(
                [rows[0] | {"answer": "1" * 64}, *rows[1:]], self.models
            )

    def test_same_answer_both_harnesses(self):
        rows = s.load(s.OUT / "cross.json")
        for changes in ({"answer": "0" * 64}, {"harness": "0" * 64}):
            with self.assertRaises(ValueError):
                audit.cross_summary(
                    [rows[0] | changes, *rows[1:]], self.models, self.index
                )
        with self.assertRaises(ValueError):
            audit.cross_summary(rows[:-1], self.models, self.index)

    def test_shortcut_and_replacement(self):
        self.assertEqual(boundary.shortcut()["matched"], 100)
        r = s.load(s.OUT / "first.json")
        obs = audit.rescore("first", r)
        self.assertEqual(obs["counts"], {"exact": 91, "early": 7, "late": 2})
        key = next(iter(r["predictions"]))
        r["predictions"][key] = False
        with self.assertRaises(ValueError):
            audit.rescore("first", r)

    def test_diagnostic_cannot_fill_primary(self):
        rows = self.controls.copy()
        i = next(i for i, r in enumerate(rows) if r.get("diagnostic", {}).get("passed"))
        rows[i] = rows[i] | {
            "status": "verdict",
            "passed": True,
            "log_hash": rows[i]["diagnostic"]["log_hash"],
        }
        with self.assertRaises(ValueError):
            audit.control_summary(rows, self.index)

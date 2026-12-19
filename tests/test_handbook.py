"""Run the reader's examples on the shipped data without a network or model."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
import handbook


class HandbookTest(unittest.TestCase):
    def test_index_covers_each_reference_once(self):
        with open("data/v7/catalog.csv", encoding="utf-8-sig") as f:
            original = list(csv.DictReader(f))
        all_rows = handbook.inventory()
        refs = [r for r in all_rows if r["id"].startswith("B")]
        self.assertEqual([r["id"] for r in refs], [r["id"] for r in original])
        self.assertEqual(
            Counter(r["type"] for r in refs), {"评测": 104, "资源": 18, "研究": 7}
        )
        self.assertEqual(len({r["id"] for r in all_rows}), len(all_rows))
        self.assertEqual(sum(bool(r["result"]) for r in refs), 13)
        ids = {r["id"]: r for r in all_rows}
        self.assertEqual(ids["B065"]["unit"], ids["B070"]["unit"])
        self.assertEqual(ids["B004"]["mode"], "方法参照")
        self.assertEqual(ids["B001"]["mode"], "未见接入")
        self.assertEqual(ids["B123"]["mode"], "原题复判")
        for row in all_rows:
            self.assertTrue(Path(row["evidence"]).exists(), row["id"])

    def test_public_worked_examples(self):
        with tempfile.TemporaryDirectory() as root:
            dest = Path(root) / "demo"
            summary = handbook.demo(dest)
            with self.assertRaises(FileExistsError):
                handbook.demo(dest)
            self.assertEqual(summary["ddr_allow"]["passed"], 16)
            self.assertEqual(summary["ddr_deny"]["false_reject"], 240)
            self.assertEqual(summary["ddr_one"]["missing"], 127)
            self.assertEqual(summary["pilot_fixed_A"]["paired_correct"], 0)
            self.assertEqual(summary["dream_infeasible"]["passed"], 9)
            self.assertEqual(summary["toy_paired"]["p"], 0.75)
            self.assertEqual(summary["toy_holm"], [0.03, 0.06, 0.06])
            for name, suite in handbook.EXAMPLES.items():
                answer = dest / (name + ".json")
                raw = subprocess.check_output(
                    [sys.executable, "tools/bench7.py", "grade", suite, str(answer)]
                )
                self.assertEqual(
                    json.loads(raw),
                    json.loads((dest / (name + ".score.json")).read_text()),
                )

    def test_summary_and_guardrails(self):
        s = handbook.snapshot()
        self.assertEqual(s["observations"]["pilot"]["hidden_pass"], 864)
        self.assertEqual(s["observations"]["stress"]["hidden_pass"], 288)
        self.assertEqual(s["reserve"]["status"], "never_dispatched")
        self.assertIsNone(s["observations"]["pilot"]["results"]["Kimi"])
        self.assertFalse(s["rankable"])
        self.assertIsNone(s["ddr_mutations"]["jedec_coverage"])
        self.assertEqual(s["enterprise_acceptance"], "pending")

    def test_weighting_changes_order(self):
        stats = handbook.transfer()
        self.assertEqual(stats["fold_sizes"], [8, 9, 13])
        self.assertEqual(stats["macro"], {"subject": 0.4573, "copy_cc": 0.4382})
        self.assertEqual(
            stats["module_weighted"], {"subject": 0.4701, "copy_cc": 0.4724}
        )

    def test_worked_history_and_invalid_answer(self):
        import bench7

        k = "00120a8e73904b8bc23d066f"
        answer = {k: [True, False, True]}
        score = bench7.grade("ddr", answer)
        self.assertEqual(
            (score["passed"], score["missing"], score["unsafe"]), (1, 127, 0)
        )
        with self.assertRaises(ValueError):
            bench7.grade("ddr", {k: [1, 0, 1]})
        with self.assertRaises(ValueError):
            bench7.parse('{"x": 1, "x": 2}')

    def test_checked_in_handbook(self):
        handbook.check()

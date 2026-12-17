"""Offline regressions for native evidence and DRAM relevance labels."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from v5 import silicon as si


class NativeControls(unittest.TestCase):
    def setUp(self):
        self.row = {"id": "case_0013", "seeds": [101, 202]}

    def make(self, passed):
        records = [
            {"stage": "behavior", "verdict": "PASS" if passed else "FAIL", "seed": s}
            for s in ([101, 202] if passed else [101])
        ]
        report = {
            "task_id": "case_0013",
            "verdict": records[-1]["verdict"],
            "stage": "behavior",
            "reward": int(passed),
            "score": int(passed),
            "seed_results": records,
        }
        if not passed:
            report["reason"] = "behavior mismatch"
        return {
            "reward.json": json.dumps(report),
            **{f"result_seed_{r['seed']}.json": json.dumps(r) for r in records},
        }

    def test_control_direction_and_early_stop(self):
        start, gold = self.make(False), self.make(True)
        pair = si.pair(self.row, start, gold)
        self.assertEqual(pair["state"], "paired")
        self.assertEqual(len(pair["starter"]["seeds"]), 1)
        for a, b in ((start, start), (gold, gold), (gold, start)):
            self.assertEqual(si.pair(self.row, a, b)["state"], "unresolved")
        bad = json.loads(start["reward.json"])
        bad["reason"] = "Command timed out after 60 seconds"
        start["reward.json"] = json.dumps(bad)
        self.assertEqual(si.pair(self.row, start, gold)["state"], "unresolved")

    def test_missing_wrong_and_forged_seed(self):
        gold = self.make(True)
        for corrupt in ("missing", "wrong", "forged", "error", "renamed", "score"):
            logs = copy.deepcopy(gold)
            report = json.loads(logs["reward.json"])
            name = "result_seed_202.json"
            if corrupt == "missing":
                del logs[name]
            if corrupt == "wrong":
                logs["result_seed_303.json"] = logs.pop(name)
            if corrupt == "forged":
                report["seed_results"][1]["seed"] = 101
                logs[name] = json.dumps(report["seed_results"][1])
            if corrupt == "error":
                report["seed_results"][1]["verdict"] = "ERROR"
                logs[name] = json.dumps(report["seed_results"][1])
            if corrupt == "renamed":
                report["task_id"] = "case_0009"
            if corrupt == "score":
                report["score"] = True
            logs["reward.json"] = json.dumps(report)
            with self.assertRaises(ValueError, msg=corrupt):
                si.read_log(self.row, logs)

    def test_screen_uses_identifier_boundaries(self):
        self.assertFalse(si.SCREEN.search("addr, sram, address, addressee, AddrGen"))
        for s in ("x_dram_hash", "_ddr_calib_done", "tFAW", "LPDDR5X", "HBM3e"):
            self.assertIsNotNone(si.SCREEN.search(s), s)

    def test_saved_controls_fully_accounted(self):
        report = json.loads((ROOT / "results/v5/silicon.json").read_text())
        self.assertEqual(report["scope"], "native_controls_only")
        self.assertIsNone(report["model_score"])
        index = json.loads((ROOT / "data/v3/index.json").read_text())["siliconbench"]
        rows = {r["id"]: r for r in report["rows"]}
        self.assertEqual(len(rows), 94)
        self.assertEqual(len(report["controls_review_subset"]), 34)
        self.assertEqual(report["source_license_at_documented_path"], 76)
        self.assertEqual(
            set(report["controls_review_subset"]),
            {k for k, r in rows.items() if si.reviewed(r)},
        )
        self.assertEqual(
            report["control_states"], si.Counter(r["state"] for r in rows.values())
        )
        self.assertEqual(report["gold_pass_seeds"], 68)
        self.assertEqual(len(index), len(report["rows"]))
        self.assertEqual({k for k, r in rows.items() if r["terms"]}, si.MENTIONS.keys())
        self.assertEqual(report["direct_jedec_tasks_identified"], [])
        for source in index:
            r = rows[source["id"]]
            self.assertEqual({k: r[k] for k in source}, source)
            if r["state"] == "paired":
                self.assertEqual(r["starter"]["verdict"], "FAIL")
                self.assertEqual(r["gold"]["verdict"], "PASS")
                self.assertEqual([s["seed"] for s in r["gold"]["seeds"]], r["seeds"])
                self.assertTrue(all(s["verdict"] == "PASS" for s in r["gold"]["seeds"]))
                self.assertEqual(r["starter"]["seeds"][-1]["verdict"], "FAIL")
            if si.reviewed(r):
                self.assertEqual(r["state"], "paired")
        for stage, counts in report["by_stage"].items():
            self.assertEqual(
                counts,
                si.Counter(r["state"] for r in rows.values() if r["stage"] == stage),
            )

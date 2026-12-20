"""Exact checking and adversarial controls on vendor independent contracts."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v19 import score, tasks


class Tasks(unittest.TestCase):
    def test_opposite_and_stable(self):
        for split in ("dev", "challenge"):
            rows = tasks.make(99, split)
            self.assertEqual(rows, tasks.make(99, split))
            for name in tasks.ALL:
                cases = [r for r in rows if r["x"]["kind"] == name]
                self.assertGreaterEqual(len(cases), 6)
                self.assertEqual(len(cases), len({str(r["x"]) for r in cases}))
                self.assertTrue(all(type(r["y"][0]) is bool for r in cases))
                self.assertEqual({r["y"][0] for r in cases}, {True, False})
                if name in tasks.ENGINEERING:
                    result = score.attack(cases)
                    self.assertEqual(result["opposite_pairs_solvable"], 0)
                    self.assertEqual(2 * result["key_ceiling"], result["n"])
                    self.assertGreater(result["stable"], 0)

    def test_disjoint(self):
        a, b = [tasks.make(123, p) for p in tasks.SPLITS]
        self.assertFalse({x["group"] for x in a} & {x["group"] for x in b})
        self.assertFalse({str(x["x"]) for x in a} & {str(x["x"]) for x in b})
        with self.assertRaises(ValueError):
            tasks.make(0, "anything")

    def test_decisions(self):
        rows = tasks.make(3, "challenge")
        truth = {r["id"]: r["y"] for r in rows}
        res = score.grade(rows, truth)
        self.assertFalse(res["rankable"])
        self.assertEqual(set(res["metrics"]), set(tasks.ALL))
        for r in res["metrics"].values():
            self.assertEqual(r["complete"], r["pairs"])
            self.assertEqual(r["wrong_release"], 0)
        bad = {k: [int(v[0]), *v[1:]] for k, v in truth.items()}
        for reply in [bad, {}, {key: [True] for key in truth}]:
            for r in score.grade(rows, reply)["metrics"].values():
                self.assertEqual(r["complete"], 0)
                self.assertGreater(r["pairs"], 0)
        with self.assertRaises(ValueError):
            score.grade(rows, {"unexpected": []})
        with self.assertRaises(ValueError):
            score.grade(rows + [rows[0]], truth)

    def test_repair(self):
        from v19.theory import repair

        x = {
            "rows": 3,
            "cols": 3,
            "spares": [1, 0],
            "links": [[0, 0], [0, 1], [0, 1]],
            "faults": [[0, 0, 0], [0, 1, 0], [1, 0, 1], [1, 0, 1]],
            "blocked": [],
            "budget": 1,
        }
        self.assertEqual(repair(x), [True, 1, 1, 0, 1])
        x["blocked"] = [0]
        self.assertEqual(repair(x)[0], False)

    def test_process(self):
        from v19.theory import screen

        x = {
            "sites": [[1, 1, 10], [1, 2, 14], [2, 1, 14]],
            "ref": [[1, 2], [2, 3]],
            "lo": 9,
            "hi": 12,
            "needed": 2,
        }
        self.assertEqual(screen(x), [True, 2, 0, 0])
        x["ref"].pop()
        self.assertEqual(screen(x), [False, 1, 0, 1])

    def test_eco(self):
        from v19.theory import eco

        x = {
            "paths": [[-1, 4], [2, 3]],
            "cells": [[[2, 1], [0, 0]], [[2, 3], [2, 1]]],
            "area": [3, 2],
            "conflicts": [],
            "budget": 1,
        }
        self.assertEqual(eco(x), [False, 2, 2, 1])

    def test_bank_priority(self):
        x = {
            "requests": [[0, 2], [0, 0], [1, 1], [1, 2]],
            "stall": [1],
            "policy": "ready",
            "deadline": 2,
        }
        self.assertEqual(tasks.bank(x), [True, 2, 1, 0, 2, 3])
        x["policy"] = "fifo"
        self.assertEqual(tasks.bank(x), [True, 2, 0, 1, 2, 3])

    def test_dv(self):
        from v19.dv import diagnose, simulate

        # hold register does not lose old payload during a stalled transfer
        stream = [[1, 0], [1, 0], [0, 1]]
        self.assertEqual(simulate(stream, 0), [-1, -1, 1])
        self.assertEqual(simulate(stream, 1), [-1, -1, 2])
        x = {
            "tests": [stream],
            "costs": [4],
            "observe": [[2]],
            "hypotheses": [0, 1],
            "budget": 4,
        }
        self.assertEqual(diagnose(x), [True, 4, 0, 1])
        x["hypotheses"] += [3, 4]
        self.assertEqual(diagnose(x), [False, -1, -1, 0])
        self.assertIn("dv", tasks.ALL)

    def test_impossible_cases(self):
        rows = tasks.make(532, "challenge")
        for k in ["repair", "eco", "dv"]:
            self.assertTrue(any(r["y"][1] == -1 for r in rows if r["x"]["kind"] == k))

    def test_public_entry(self):
        import tempfile

        from v19 import panel

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            a = panel.freeze(root, 123)
            self.assertTrue(a["hidden"])
            with self.assertRaises(FileExistsError):
                panel.freeze(root, 123)
            self.assertEqual(a, panel.check(root))
            self.assertEqual(len(panel.ORDER), 6)
            self.assertEqual(panel.stats([4] * 6, 4)["use"], "admission")
            self.assertFalse(panel.stats([0, 0, None], 4)["discriminating"])
            self.assertEqual(panel.stats([4, 0, 3, 3, 3, 3], 4)["use"], "diagnostic")
            (root / "holdout.json").write_text("[]")
            with self.assertRaises(ValueError):
                panel.check(root)

    def test_one_corrupted_observation(self):
        from v19.dv import diagnose

        stream = [[1, 0], [1, 0], [0, 1]]
        x = {
            "tests": [stream],
            "costs": [4],
            "observe": [[2]],
            "hypotheses": [0, 1],
            "budget": 11,
            "lies": 1,
        }
        self.assertEqual(diagnose(x), [False, 12, 0, 1])

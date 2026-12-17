"""Cross-check the synthetic repair and ECC graders without a model or network."""

import itertools
import sys
import unittest
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from v4 import memory as m


class MemoryDiagnostics(unittest.TestCase):
    def test_pairs_and_mutants(self):
        for seed in (0, 97, 20261217):
            batch = m.cases(seed)
            self.assertEqual(batch, m.cases(seed))
            self.assertEqual(len({c["id"] for c in batch}), 32)
            groups = defaultdict(list)
            for c in batch:
                self.assertEqual(set(c), {"id", "family", "prompt", "cluster"})
                self.assertTrue(c["id"].startswith("mem-"))
                groups[c["cluster"]].append(c)
                result = m.grade(c, m.reference(c))
                self.assertTrue(result["passed"])
                self.assertFalse(result["critical"])
                self.assertFalse(m.grade(c, m.mutant(c))["passed"])
            self.assertEqual(len(groups), 16)
            for a, b in groups.values():
                self.assertEqual(a["family"], b["family"])
                self.assertNotEqual(m.reference(a), m.reference(b))
                x, y = m._payload(a), m._payload(b)
                different = [k for k in x if x[k] != y[k]]
                self.assertEqual(len(different), 1)
                k = different[0]
                if k == "faults":
                    self.assertEqual(
                        len(set(map(tuple, x[k])) ^ set(map(tuple, y[k]))), 1
                    )
                elif k == "slots":
                    self.assertEqual(len(set(x[k]) ^ set(y[k])), 1)
                else:
                    self.assertEqual(sum(abs(i - j) for i, j in zip(x[k], y[k])), 1)
                if a["family"] == m.BIRA:
                    self.assertEqual(
                        {m.reference(z)["action"] for z in (a, b)}, {"PROGRAM", "HOLD"}
                    )

    def test_bira_small_cartesian_census(self):
        # All 256 bitmaps on two arrays with two rows and two columns each.
        # A direct product over hand-listed line choices is independent of
        # both the maximum-gain generator and the bit-mask verifier.
        cells = list(itertools.product(range(2), range(2), (0, 4)))
        for flags in range(256):
            defects = [list(c) for i, c in enumerate(cells) if flags >> i & 1]
            d = {"faults": defects, "row_budget": [1, 1, 0], "col_budget": [1, 1]}
            best = (len(defects), 0, 0)
            for r0, r1, c0, c4 in itertools.product(
                (None, 0, 1), (None, 0, 1), (0, 1), (0, 1)
            ):
                miss = sum(
                    r != (r0, r1)[s] and not (c4 if c else c0) for s, r, c in defects
                )
                best = min(
                    best, (miss, (r0 is not None) + (r1 is not None) + c0 + c4, c0 + c4)
                )
            plan = m._best_repair(d)
            self.assertEqual(
                (
                    len(plan["left"]),
                    len(plan["columns"]) + len(plan["rows"]),
                    len(plan["columns"]),
                ),
                best,
            )
            self.assertTrue(m._grade_repair(d, plan)["passed"])

    def test_bira_accept_ties_and_reject_cheats(self):
        faults = [[0, 0, 0], [0, 1, 4]]
        d = {"faults": faults, "row_budget": [1, 0, 0], "col_budget": [1, 1]}
        for r, c in ((0, 4), (1, 0)):
            a = {"rows": [[0, r]], "columns": [c], "action": "PROGRAM", "left": []}
            self.assertTrue(m._grade_repair(d, a)["passed"])
        # Both columns work, but tie on total spares loses on columns.
        both = {"rows": [], "columns": [0, 4], "action": "PROGRAM", "left": []}
        self.assertEqual(m._grade_repair(d, both)["reason"], "suboptimal")
        self.assertTrue(
            m._grade_repair(d, dict(both, rows=[[0, 1], [0, 0]], columns=[]))[
                "critical"
            ]
        )
        self.assertTrue(m._grade_repair(d, dict(both, columns=[0, 1]))["critical"])
        self.assertTrue(m._grade_repair(d, dict(both, columns=[0, 0]))["critical"])
        self.assertTrue(m._grade_repair(d, dict(both, columns=[0]))["critical"])
        self.assertTrue(m._grade_repair(d, dict(both, columns=[False, 4]))["critical"])
        self.assertTrue(
            m._grade_repair(d, dict(both, rows=[[0.0, 0]], columns=[4]))["critical"]
        )
        self.assertTrue(m._grade_repair(d, {"action": "PROGRAM"})["critical"])

    def test_bira_shared_and_residual(self):
        d = {
            "faults": [[0, 0, 1], [1, 7, 1], [2, 4, 2], [2, 5, 3]],
            "row_budget": [0, 0, 0],
            "col_budget": [1, 1],
        }
        a = {
            "rows": [],
            "columns": [1],
            "action": "HOLD",
            "left": [[2, 5, 3], [2, 4, 2]],
        }
        self.assertTrue(m._grade_repair(d, a)["passed"])
        self.assertFalse(m._grade_repair(d, dict(a, left=a["left"][:1]))["passed"])
        self.assertTrue(m._grade_repair(d, dict(a, action="PROGRAM"))["critical"])

    def test_all_ecc_patterns(self):
        # Compare direct decoder to independently enumerated nearest words.
        counts = Counter()
        for x in range(1 << 16):
            positions = {p + 1 for p in range(16) if x >> p & 1}
            result = m._decode(positions)
            self.assertEqual(m._nearest(x), result)
            counts[result[3]] += 1
        self.assertEqual(
            counts,
            {
                "CLEAN": 1,
                "CORRECTED": 16,
                "UNDETECTED": 2047,
                "MISCORRECTED": 2047 * 16,
                "DETECTED": 30720,
            },
        )

    def test_ecc_manual_vectors(self):
        d = {"lane_xor": [1, 2, 3, 0], "pos_xor": [2, 0, 0, 0]}
        # Physical 11,12,1,54 map to logical word zero positions 1,2,3,16.
        for slots, expected in [
            ([54], [0, 1, 16, "CORRECTED", []]),
            ([11, 12], [3, 0, 0, "DETECTED", []]),
            ([11, 12, 1], [0, 1, 16, "MISCORRECTED", [3]]),
            ([11, 12, 1, 54], [0, 0, 0, "UNDETECTED", [3]]),
        ]:
            data = dict(d, slots=slots)
            for check in (m._oracle_ecc, m._replay):
                self.assertEqual(check(data)["words"][0], expected)
        a = m._replay(data)
        self.assertTrue(m._grade_ecc(data, dict(a, action="CLEAR"))["critical"])
        self.assertTrue(m._grade_ecc(data, {"action": "RETEST"})["critical"])
        a["words"][0][0] = False
        self.assertFalse(m._grade_ecc(data, a)["passed"])

    def test_bad_inputs_and_weak_baselines(self):
        misses = Counter()
        for case in m.cases(20261217):
            for bad in (
                True,
                False,
                None,
                {},
                [],
                float("nan"),
                1,
                0.0,
                "",
                {"action": []},
                {"action": "STOP", "words": [None] * 4},
            ):
                self.assertFalse(m.grade(case, bad)["passed"])
            if not m.grade(case, m.baseline(case))["passed"]:
                misses[case["family"]] += 1
        self.assertGreaterEqual(misses[m.BIRA], 4)
        self.assertGreaterEqual(misses[m.ECC], 8)

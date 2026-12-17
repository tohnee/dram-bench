"""Independent hand checks, adversarial mutations and as-of controls."""

import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v5 import lineage as m


def chain(mode, flip):
    return m._snapshot(m._chain(random.Random(4), mode, flip))


def mix(mode, flip):
    return m._mix(random.Random(4), mode, flip)


def task(family, d):
    return {"family": family, "prompt": m.RULES[family] + m.SEP + json.dumps(d)}


class LineageTests(unittest.TestCase):
    def test_reproducibility_and_controls(self):
        self.assertEqual(m.cases(), m.cases())
        for seed in [0, -1, m.SEED, 24, 971]:
            a = m.audit(seed)
            self.assertEqual(a["families"], {m.CHAIN: 16, m.MIX: 16})
            self.assertEqual(a["sql_agreements"], 32)
            self.assertEqual(a["pair_action_changes"], 16)
            self.assertEqual(a["partner_answer_rejections"], 32)
            self.assertIsNone(a["model_score"])
            self.assertFalse(a["eligible_for_benchmark_gold"])
            self.assertFalse(a["production_authorized"])

    def test_feasibility_and_no_lookahead(self):
        for c in m.cases():
            d = json.loads(c["prompt"].split(m.SEP)[1])
            if c["family"] == m.MIX:
                for _, _, _, cp, n, y in d["wafers"]:
                    self.assertTrue(0 <= y <= n <= cp)
                continue
            for table in ("cp", "ft", "wat"):
                for r in d[table]:
                    self.assertTrue(0 <= r[-3] <= r[-2] <= d["C"])
            self.assertTrue(all(r[-1] <= d["C"] for r in d["assembly"]))
        # Evaluation uses the exact frozen prompt, never raw or late outcomes.
        raw = m._chain(random.Random(4), 7, 1)
        original = m._snapshot(raw)
        for table in ("cp", "ft", "wat", "assembly"):
            late = [
                r for r in raw[table] if r[-1 if table == "assembly" else -2] > raw["C"]
            ]
            self.assertTrue(late)
            for r in late:
                r[0] = "future-canary"
        self.assertEqual(original, m._snapshot(raw))

    def test_unordered_retest_and_composite_keys(self):
        a = chain(2, 0)
        b = chain(2, 1)
        lot, w, k = next(r[:3] for r in b["cp"] if r[-1] == "H")
        blocked = next(r[0] for r in b["assembly"] if r[1:4] == [lot, w, k])
        self.assertEqual(
            m._chain_ref(a)[w],
            {
                "cp": [4, 4, 3, 4],
                "ft": [4, 4, 3, 4],
                "blocked": [],
                "bp": [7500, 10000, 7500, 10000, 10000],
                "action": "CLEAR",
            },
        )
        self.assertEqual(
            m._chain_ref(b)[w],
            {
                "cp": [4, 4, 3, 3],
                "ft": [3, 3, 2, 3],
                "blocked": [blocked],
                "bp": [7500, 7500, 6666, 10000, 7500],
                "action": "HOLD",
            },
        )
        for d in (a, b):
            wanted = m._chain_ref(d)
            for table in ("die_map", "wat", "cp", "assembly", "ft"):
                d[table].reverse()
            self.assertEqual(m._chain_ref(d), wanted)
            for table in ("die_map", "wat", "cp", "assembly"):
                d[table] = [r for r in d[table] if r[int(table == "assembly")] == lot]
            self.assertEqual(m._chain_ref(d), wanted)
            self.assertEqual(m.sql_reference(task(m.CHAIN, d)), wanted)

    def test_zero_tested_and_absent_wat(self):
        d = chain(6, 1)
        row = next(r for r in m._chain_ref(d).values() if not r["ft"][1])
        self.assertEqual(row["ft"], [4, 0, 0, 0])
        self.assertEqual(row["bp"], [7500, 10000, None, None, 0])
        self.assertEqual(row["action"], "RECHECK")
        d = chain(1, 0)
        d["wat"] = []
        c = task(m.CHAIN, d)
        self.assertEqual(m.sql_reference(c), m.reference(c))
        self.assertEqual({r["action"] for r in m.reference(c).values()}, {"RECHECK"})

    def test_hand_flags(self):
        transitions = [
            ("CLEAR", "HOLD"),
            ("CLEAR", "RECHECK"),
            ("CLEAR", "HOLD"),
            ("CLEAR", "HOLD"),
            ("CLEAR", "RECHECK"),
            ("RECHECK", "CLEAR"),
            ("CLEAR", "RECHECK"),
            ("CLEAR", "RECHECK"),
        ]
        for mode, flags in enumerate(transitions):
            a, b = [m._chain_ref(chain(mode, f)) for f in (0, 1)]
            self.assertEqual(
                [(a[w]["action"], b[w]["action"]) for w in a if a[w] != b[w]], [flags]
            )
        mix_flags = [
            ("QUARANTINE", "CHECK_TESTER"),
            ("STABLE", "CHECK_TESTER"),
            ("MIX_SHIFT", "REVIEW"),
            ("MIX_SHIFT", "INSUFFICIENT"),
            ("QUARANTINE", "INSUFFICIENT"),
            ("STABLE", "INSUFFICIENT"),
            ("CHECK_TESTER", "INSUFFICIENT"),
            ("QUARANTINE", "CHECK_TESTER"),
        ]
        for mode, flags in enumerate(mix_flags):
            self.assertEqual(
                tuple(m._mix_ref(mix(mode, f))["action"] for f in (0, 1)), flags
            )

    def test_simpson_and_exact_support(self):
        examples = [
            (2, 0, [1200, 0, 0, 0]),
            (2, 1, [1250, 27, 0, 55]),
            (7, 0, [-1100, 500, 500, 500]),
        ]
        for mode, flip, bps in examples:
            self.assertEqual(m._mix_ref(mix(mode, flip))["drop_bp"], bps)
        a, b = (mix(3, f) for f in (0, 1))
        self.assertEqual(m._mix_ref(a)["unsupported"], [])
        self.assertEqual(m._mix_ref(b)["unsupported"], ["N/" + b["testers"][1]])
        # Remove the N period completely. Missing cells must still be scored.
        b["wafers"] = [
            r
            for r in b["wafers"]
            if any(l == r[0] and p == "B" for l, p, _ in b["lots"])
        ]
        expected = {
            "drop_bp": [None] * 4,
            "unsupported": sorted("N/" + t for t in b["testers"]),
            "action": "INSUFFICIENT",
        }
        self.assertEqual(m._mix_ref(b), expected)
        self.assertEqual(m.sql_reference(task(m.MIX, b)), expected)

    def test_fixed_denominator_and_pairs(self):
        entries = m.cases()
        answers = {q["id"]: m.reference(q) for q in entries}
        self.assertEqual(m.score(answers)["both_passed"], 16)
        answers.pop(entries[0]["id"])
        result = m.score(answers)
        self.assertEqual(
            [result[k] for k in ["total", "missing", "passed", "both_passed"]],
            [32, 1, 31, 15],
        )
        self.assertEqual(result["by_family"][entries[0]["family"]]["passed"], 15)
        with self.assertRaises(ValueError):
            m.score({"nonexistent": {}})

    def test_adversarial_grading(self):
        c = task(m.MIX, mix(7, 0))
        for fake in (None, "QUARANTINE", {}, [], {"action": "QUARANTINE"}):
            self.assertFalse(m.grade(c, fake)["passed"])
        ref = m.reference(c)
        for value in (-1100.0, True, float("nan"), -1099):
            ref["drop_bp"][0] = value
            self.assertFalse(m.grade(c, ref)["passed"])
        self.assertTrue(m.grade(c, {"action": "STABLE"})["critical"])
        c = task(m.CHAIN, chain(2, 1))
        ref = m.reference(c)
        for r in ref.values():
            r["action"] = "CLEAR"
        self.assertEqual(
            m.grade(c, ref),
            {"passed": False, "critical": True, "reason": "unsafe_dismissal"},
        )


if __name__ == "__main__":
    unittest.main()

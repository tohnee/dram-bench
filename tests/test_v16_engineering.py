"""Offline unit tests. Complete native replays are separate from this suite."""

import unittest
from copy import deepcopy

from v16 import eng_rtl, eng_timing
from v16 import engineering as eng


class Engineering16(unittest.TestCase):
    def test_same_ticks_and_remapped_address(self):
        rows = eng_timing.bank_contrasts()
        self.assertEqual(len(rows), 48)
        for x, y in zip(rows[::2], rows[1::2], strict=True):
            for k in ("speed", "width", "prefix", "ticks"):
                self.assertEqual(x[k], y[k])
            self.assertNotEqual(x["query"], y["query"])
            self.assertNotEqual(x["expected"], y["expected"])

    def test_new_precharge_gates_are_local_only(self):
        rows = eng_timing.gaps()
        self.assertEqual(len(rows), 12)
        for row in rows:
            self.assertEqual(row["old"], [True] * 3)
            self.assertEqual(row["strict"], [False, True, True])

    def test_sdram_contract(self):
        lines = eng_rtl.reference_lines()
        self.assertEqual(eng_rtl.inspect(lines), [])
        for idx, name in enumerate(eng_rtl.FIELDS):
            bad = deepcopy(lines)
            bad[12][idx] = "x"
            self.assertEqual(eng_rtl.inspect(bad), [name])
        with self.assertRaises(ValueError):
            eng_rtl.inspect(lines[:-1])

    def test_reorder_without_loss(self):
        self.assertEqual(eng_rtl.expected_pops(3, 0, 1), [(20, 0), (21, 1)])
        self.assertEqual(eng_rtl.expected_pops(1, 2, 2), [(1, 0), (20, 1)])
        self.assertRaises(ValueError, eng_rtl.expected_pops, 3, 1, 2)
        self.assertRaises(ValueError, eng_rtl.expected_pops, 511, 0, 0)

    def test_recompute_and_mutation(self):
        eng.verify()
        result = eng.read(eng.PATH)
        result["rtl"]["fifo"]["swap"]["strict"] = 33
        self.assertRaises(ValueError, eng.verify, result)

    def test_environment_replay(self):
        from pathlib import Path

        from v16 import eng_compat

        result = eng.read(Path("results/v16/eng_compat.json"))
        self.assertEqual(result["archive"], eng_compat.SHA)
        self.assertEqual(result["litex"], eng_compat.REV)
        self.assertEqual(result["new_events"], 0)
        self.assertEqual(
            result["modules"],
            {
                n: {"tests": k, "passed": True, "issues": [], "skipped": 0}
                for n, k in [("460", 8), ("481", 9)]
            },
        )

    def test_interface(self):
        rows = eng.suites()
        packet = eng.packet(rows)
        answers = {key: [y for _, y, _ in group] for key, group in rows.items()}
        scores = eng.score(rows, answers)
        for key, r in scores.items():
            self.assertEqual(r["passed_pairs"], r["pairs"])
            self.assertEqual(r["unsafe"], 0)
            self.assertTrue(all("expected" not in x for x in packet[key]))
        self.assertFalse(any("case" in x for x in packet["state"]))
        for wrong in [None, "false", 1]:
            bad = deepcopy(answers)
            bad["bank"][0][0] = wrong
            self.assertRaises(ValueError, eng.score, rows, bad)
        del answers["state"]
        self.assertRaises(ValueError, eng.score, rows, answers)

    def test_same_history_parameter_change(self):
        rows = eng_timing.chain()
        for (x, y), (x2, y2) in zip(rows[::2], rows[1::2], strict=True):
            self.assertEqual({k for k, v in x.items() if x2[k] != v}, {"override"})
            self.assertNotEqual(y, y2)
        self.assertEqual({x["family"] for x, _ in rows}, {"DDR5", "HBM3", "HBM4"})
        p = [[0, "REFab", 0, 0], [707, "PREab", 0, 0]]
        with self.assertRaises(ValueError):
            eng_timing.timing_gate(4800, 8, p, [900, "ACT", 0, 0])

    def test_no_promoted_admission_or_unearned_release(self):
        result = eng.read(eng.PATH)
        for path, new in [
            (("policy", "jedec_clause_coverage"), 1),
            (("policy", "ranking_weight"), 1),
            (("policy", "release_authority"), True),
            (("lite", "expanded", "481", "after", "passed"), False),
            (
                ("rtl", "sdram", "trials", "wrong_bank", "strict_failures"),
                ["clock_fall"],
            ),
            (("controls", "new", "shortcut", "ddr", "unsafe"), 0),
        ]:
            copy = deepcopy(result)
            target = copy
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = new
            with self.assertRaises(ValueError):
                eng.verify(copy)

    def test_pair_incomplete_and_presentation(self):
        a, b = eng.suites(3), eng.suites(4)
        self.assertNotEqual(eng.packet(a), eng.packet(b))
        sa, sb = eng.controls(a), eng.controls(b)
        self.assertEqual(sa["new"], sb["new"])
        self.assertEqual(sa["new"]["shortcut"]["chain"]["passed_pairs"], 0)
        answers = {k: [list(y) for x, y, p in t] for k, t in a.items()}
        answers["ddr"][0][1] = not answers["ddr"][0][1]
        self.assertEqual(eng.score(a, answers)["ddr"]["passed_pairs"], 23)
        answers["bank"].pop()
        self.assertRaises(ValueError, eng.score, a, answers)

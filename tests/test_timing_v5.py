"""Independent command-window, recovery, counterexample and scoring controls."""

import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v5 import timing as t


class Timing(unittest.TestCase):
    def test_hand_label_and_mutation_inventory(self):
        a = t.audit()
        self.assertEqual(
            (a["cases"], a["legal_cases"], a["illegal_cases"]), (109, 66, 43)
        )
        self.assertIsNone(a["official_clause_coverage"])
        self.assertEqual((a["timing_rules"], a["state_rules"]), (16, 5))
        self.assertEqual((a["mutants_killed"], a["mutants_total"]), (21, 21))
        self.assertEqual((a["rejected_lines"], a["multi_cause_lines"]), (54, 10))
        self.assertFalse(a["jedec_compliance"])
        self.assertIsNone(a["model_score"])
        for name, cov in a["coverage"].items():
            self.assertGreater(cov["isolated_kills"], 0)
            outcomes = {"-1", "0", "1"} if name in t.TIMERS else {"reject", "accept"}
            self.assertEqual(set(cov["witnesses"]), outcomes)

    def test_independent_clock_shifts_and_isomorphic_ranks(self):
        for c in t.cases():
            events = [
                [
                    cycle + 337,
                    op,
                    1 - rank,
                    3 - g if g >= 0 else g,
                    1 - b if b >= 0 else b,
                    addr,
                ]
                for cycle, op, rank, g, b, addr in c["events"]
            ]
            expected = t.reference(c)
            self.assertEqual(t.diagnose(events), expected)
            self.assertEqual(t.scan(events), expected)

    def test_differential_random_traces(self):
        # Include repeated clocks, large empty intervals and refused operations.
        rng = random.Random(5627)
        for _ in range(160):
            events = []
            clock = 0
            for _ in range(64):
                clock += rng.choice([0, 0, 1, 2, 4, 6, 9, 10, 15, 18, 24, 35, 44])
                op = rng.choice(
                    ["ACT", "ACT", "ACT", "RD", "WR", "PRE", "PREA", "REFab"]
                )
                events.append(
                    t._event(clock, op, rng.randrange(16), rng.choice([1, 7, 7]))
                )
            self.assertEqual(t.scan(events), t.diagnose(events))

    def test_cross_rank_burst_boundaries(self):
        # Write DQ occupies [18,22). RD must reach DQ at >=24, hence command >=13.
        e = t._event
        trace = [e(0, "ACT", 8), e(1, "ACT"), e(10, "WR", 8), e(12, "RD"), e(13, "RD")]
        self.assertEqual(t.diagnose(trace)["violations"], [[4, ["tRTRS"]]])

    def test_atomic_precharge_all(self):
        # PREA @26 cannot close bank 0 while bank 2 remains tRAS-blocked.
        e = t._event
        trace = [
            e(0, "ACT"),
            e(4, "ACT", 2),
            e(26, "PREA"),
            e(26, "RD"),
            e(29, "PREA"),
            e(32, "PREA"),
            e(41, "REFab"),
            e(42, "REFab"),
        ]
        self.assertEqual(
            t.diagnose(trace)["violations"],
            [[3, ["tRAS"]], [5, ["tRTP"]], [7, ["tRP"]]],
        )

    def test_recent_issue_is_not_the_whole_window(self):
        # Even with intervening commands the oldest accepted ACT is still in tFAW.
        e = t._event
        trace = [
            e(0, "ACT"),
            e(4, "ACT", 2),
            e(8, "ACT", 4),
            e(12, "ACT", 6),
            e(16, "ACT", 8),
            e(18, "ACT", 1),
            e(19, "ACT", 1),
        ]
        self.assertEqual(t.diagnose(trace)["violations"], [[6, ["tFAW"]]])

    def test_row_and_state_overlap_and_same_cycle_retry(self):
        e = t._event
        trace = [
            e(0, "ACT"),
            e(0, "RD", 0, 4),
            e(1, "PRE"),
            e(1, "ACT", 8),
            e(1, "RD", 8),
        ]
        self.assertEqual(
            t.diagnose(trace)["violations"],
            [
                [2, ["CA_BUSY", "ROW_MISS", "tRCD"]],
                [3, ["tRAS"]],
                [5, ["CA_BUSY", "tRCD"]],
            ],
        )

    def test_invalid_commands_and_unknown_mutant(self):
        for x in (
            [True, "ACT", 0, 0, 0, 1],
            [1, "PRE", 0, 1, 0, 4],
            [1, "REFab", 2, -1, -1, -1],
            [1, "WR", 1, 4, 1, 0],
            [1, "RD", 1, 2, 1, -1],
            [1, "PREA", 1, 2, 1, -1],
            [1, "NOT_A_COMMAND", 1, 2, 1, -1],
            ["1", "WR", 1, 0, 1, 0],
        ):
            with self.assertRaises(ValueError):
                t.diagnose([x])
        with self.assertRaises(ValueError):
            t.diagnose([t._event(1, "ACT"), t._event(0, "WR")])
        with self.assertRaises(ValueError):
            t.diagnose([], disabled="typo")

    def test_strict_score_and_permutation(self):
        c = dict(
            events=[t._event(0, "ACT"), t._event(1, "RD", 0, 5), t._event(2, "WR")]
        )
        gold = {"violations": [[3, ["tRCD"]], [2, ["tRCD", "ROW_MISS"]]]}
        self.assertTrue(t.grade(c, gold)["passed"])
        self.assertTrue(t.grade(c, {"violations": []})["critical"])
        for answer in (
            None,
            [],
            {"violations": {}},
            {"violations": [[True, ["tRCD"]]]},
            {"violations": [[3, ["tRCD", "tRCD"]]]},
            {"violations": [[3, ["tRCD"]], [3, ["tRCD"]]]},
            {"violations": [[2, ["n/a"]]]},
            {"violations": [[0, ["tRC"]]]},
        ):
            self.assertEqual(t.grade(c, answer)["reason"], "invalid_or_missing")
        with self.assertRaises(ValueError):
            t.score({"bad id": {}})

    def test_reference_and_baselines(self):
        q = t.cases()
        perfect = t.score({x["id"]: t.reference(x) for x in q})
        self.assertEqual((perfect["passed"], perfect["all_pass_groups"]), (109, 46))
        missing = t.score({})
        self.assertEqual(
            (missing["total"], missing["passed"], missing["missing"]), (109, 0, 109)
        )
        null = t.score({x["id"]: {"violations": []} for x in q})
        self.assertEqual((null["passed"], null["missed_trace"]), (66, 43))
        self.assertEqual(null["by_legality"]["illegal"]["passed"], 0)

    def test_public_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "delivery"
            subprocess.run(
                [sys.executable, t.__file__, "export", str(path)],
                capture_output=True,
                check=True,
            )
            self.assertEqual(len(list(path.glob("*.json"))), 109)
            for q in t.cases():
                record = json.loads((path / (q["id"] + ".json")).read_text())
                self.assertEqual(record, dict(id=q["id"], prompt=q["prompt"]))
                self.assertEqual(
                    json.loads(record["prompt"].split("Events: ")[-1]), q["events"]
                )


if __name__ == "__main__":
    unittest.main()

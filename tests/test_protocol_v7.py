import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v6 import ddr


class Protocol(unittest.TestCase):
    def setUp(self):
        from v7 import protocol

        self.p = protocol

    def test_all_four_previous_false_accepts_and_legal_neighbours(self):
        for rate, width in ddr.PROFILES:
            act = [0, "ACT", 0, 0]
            wr = [100, "WR", 0, 0]
            for op, h, b in [
                ("RD", [act], 1),
                ("ACT", [act], 0),
                ("PREpb", [act, wr], 0),
                ("RD", [act, wr], 0),
            ]:
                for t in ([100, 101, 102] if len(h) == 1 else [102, 104, 106]):
                    self.assertTrue(
                        self.p.violations(rate, width, h, [t, op, 0, b]),
                        (rate, width, op, t),
                    )
            self.assertFalse(
                self.p.violations(rate, width, [act, wr], [250, "RD", 0, 0])
            )
            self.assertFalse(
                self.p.violations(rate, width, [act, wr], [250, "PREpb", 0, 0])
            )

    def test_wrong_width_invalid_prefix_and_unknown_commands_never_pass(self):
        for rate, w, h, q in [
            (4800, 4, [], [0, "ACT", 0, 0]),
            (4800, 8, [], [1, "MPC", 0, 0]),
            (4800, 8, [[0, "RD", 0, 0]], [90, "ACT", 0, 0]),
            (4800, 16, [], [1, "ACT", 5, 0]),
            (4800, 8, [], [True, "ACT", 0, 0]),
        ]:
            with self.assertRaises(ValueError):
                self.p.violations(rate, w, h, q)

    def test_all_existing_boundaries_and_per_rule_visibility(self):
        for c in ddr.cases():
            for tick, want in zip(c["ticks"], c["expected"]):
                self.assertEqual(
                    not self.p.violations(
                        c["speed"], c["width"], c["prefix"], [tick, *c["query"]]
                    ),
                    want,
                    c["id"],
                )
        h = [[8 * i, "ACT", i, 0] for i in range(4)]
        self.assertEqual(
            set(self.p.violations(4800, 8, h, [31, "ACT", 0, 1])), {"tFAW", "tRRD_S"}
        )
        self.assertEqual(
            set(
                self.p.violations(4800, 8, h, [31, "ACT", 0, 1], mutation=("tFAW", -1))
            ),
            {"tRRD_S"},
        )

    def test_rolling_four_act_and_reset(self):
        h = [[8 * i, "ACT", i % 4, i // 4] for i in range(5)]
        # fifth at 32, remove the oldest activation when evaluating the sixth.
        self.assertFalse(self.p.violations(4800, 8, h, [40, "ACT", 1, 1]))
        a = [[0, "ACT", 0, 0], [100, "PREab", 0, 0]]
        self.assertIn("read_closed", self.p.violations(4800, 8, a, [500, "RD", 0, 0]))
        self.assertIn("preall_ref", self.p.violations(4800, 8, a, [138, "REFab", 0, 0]))
        self.assertFalse(self.p.violations(4800, 8, a, [139, "REFab", 0, 0]))

    def test_write_recovery_and_turnaround_edges(self):
        for speed, wr, wtr in [(4800, 119, 70), (5600, 137, 80)]:
            h = [[0, "ACT", 0, 0], [100, "WR", 0, 0]]
            for cmd, gap in [("PREpb", wr), ("PREab", wr), ("RD", wtr)]:
                self.assertEqual(
                    [
                        not self.p.violations(speed, 8, h, [t + 100, cmd, 0, 0])
                        for t in (gap - 1, gap, gap + 1)
                    ],
                    [False, True, True],
                )

    def test_explicit_local_refresh_deadline(self):
        a = [[10, "REFab", 0, 0]]
        for rate, limit in [(4800, 9375), (5600, 10924)]:
            self.assertEqual(
                [self.p.refresh_due(rate, a, 10 + limit + i) for i in (-1, 0, 1)],
                ["early", "due", "late"],
            )
            self.assertEqual(self.p.refresh_due(rate, [], 999999), "insufficient")

    def test_shifted_twins_and_coverage(self):
        rows = self.p.probes(913)
        self.assertGreater(len(rows), 80)
        self.assertEqual(len({row["id"] for row in rows}), len(rows))
        report = self.p.mutations(rows)
        self.assertEqual(report["masked"], ["4800B-x8-tFAW", "5600B-x8-tFAW"])
        self.assertEqual(report["isolated"], report["injections"])
        self.assertIsNone(report["jedec_coverage"])
        self.assertEqual(sum(x["kind"] == "scope" for x in rows), 16)
        for r in rows:
            self.assertEqual(
                [
                    not self.p.violations(
                        r["speed"], r["width"], r["prefix"], [t, *r["query"]]
                    )
                    for t in r["ticks"]
                ],
                r["expected"],
                r["id"],
            )

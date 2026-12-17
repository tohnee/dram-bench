"""Offline integrity checks. Native replay is a separate isolated command."""

import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v5 import dram_native as audit


class NativeDRAM(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lock = json.loads(audit.LOCK.read_text())
        cls.saved = json.loads(audit.REPORT.read_text())
        cls.rows = {x["id"]: x for x in cls.saved["rows"]}

    def test_recorded_evidence(self):
        audit.verify(self.lock, self.saved)
        self.assertFalse(self.saved["eligible_for_model_scoring"])
        self.assertIsNone(self.saved["jedec_coverage"])
        self.assertEqual(self.saved["official_nonempty_net_tests_passed"], 10)
        self.assertEqual(self.saved["public_families"], 9)
        self.assertEqual(self.saved["stock_builders"], 10)
        self.assertEqual(len(self.rows), self.saved["diagnostic_groups"])
        self.assertEqual(
            {k.split("/")[0] for k in self.rows},
            set(self.lock["profiles"]) | set(audit.MODIFIED),
        )

    def test_contract_requires_stock_negative_and_boundary_controls(self):
        for name in self.lock["profiles"]:
            self.assertEqual(
                self.rows[name + "/closed-read"]["observed"], [False, False]
            )
            self.assertEqual(
                self.rows[name + "/double-act"]["observed"], [False, False]
            )
            for op in (
                "activate-read",
                "activate-write",
                "activate-precharge",
                "refresh-recovery",
            ):
                row = self.rows[name + "/" + op]
                self.assertEqual(
                    row["ticks"][-3:],
                    list(range(row["ticks"][-2] - 1, row["ticks"][-2] + 2)),
                )
                self.assertEqual(row["observed"][-3:], [False, True, True])

    def test_faw_window_is_observable_and_separate(self):
        a = self.rows["ddr3_8banks/fifth-activate"]
        b = self.rows["ddr3_8banks/sliding-window"]
        self.assertEqual(a["ticks"][-3:], [23, 24, 25])
        self.assertEqual(b["ticks"][-3:], [29, 30, 31])
        self.assertEqual(b["ticks"][-3] - b["prefix"][-1][0], 5)
        self.assertEqual(a["observed"][-3:], [False, True, True])
        self.assertEqual(b["observed"][-3:], [False, True, True])

    def test_known_conflicts_are_not_silently_accepted(self):
        expected = {
            "ddr2/all-precharge": 28,
            "ddr4/all-precharge": 32,
            "ddr3/self-refresh-dwell": 4,
            "ddr4/self-refresh-dwell": 7,
            "hbm2/self-refresh-dwell": 9,
            "ddr4/other-group-activate": 4,
        }
        self.assertEqual(set(self.saved["disagreements"]), set(expected))
        for key, boundary in expected.items():
            row = self.rows[key]
            self.assertEqual(row["ticks"], [1, boundary - 1, boundary, boundary + 1])
            self.assertEqual(row["expected"], [False, False, True, True])
            self.assertEqual(row["observed"], [True] * 4)
        counts = self.saved["counts"]
        self.assertEqual(counts["accept_unexpected"], 12)
        self.assertEqual(counts["compared_ticks"], 374)
        self.assertEqual(counts["observation_only_ticks"], 7)
        self.assertIsNone(self.rows["ddr4/long-idle"]["expected"])

    def test_unknown_or_ambiguous_coordinate_fails_closed(self):
        class Coord:
            def __init__(self, group):
                self.bank_group = group
                self.bank = 0

        class Net:
            pass

        net = Net()
        net.transitions = {(Coord(0), "ACT"): [10], (Coord(1), "ACT"): [11]}

        self.assertEqual(audit.transitions(net, "ACT/g1"), [11])
        for target in ["ACT/b1", "ACT/p1", "ACT/r0"]:
            with self.assertRaises(ValueError):
                audit.transitions(net, target)
        net.transitions[(Coord(0), "ACT")] = [12]
        with self.assertRaises(ValueError):
            audit.transitions(net, "ACT")

    def test_rejects_inconsistent_report_and_claims(self):
        for mutation in (
            lambda x: x["rows"].pop(),
            lambda x: x["rows"].append(x["rows"][0]),
            lambda x: x["rows"][0]["observed"].__setitem__(0, 0),
            lambda x: x["rows"][0]["observed"].__setitem__(0, True),
            lambda x: x.update(disagreements=[]),
            lambda x: x.update(eligible_for_model_scoring=True),
            lambda x: x.update(jedec_coverage=1),
        ):
            altered = copy.deepcopy(self.saved)
            mutation(altered)
            with self.assertRaises(ValueError):
                audit.verify(self.lock, altered)

    def test_rejects_different_upstream(self):
        changed = copy.deepcopy(self.lock)
        changed["archive"]["revision"] = "0" * 40
        with self.assertRaises(ValueError):
            audit.check_archive(changed)


if __name__ == "__main__":
    unittest.main()

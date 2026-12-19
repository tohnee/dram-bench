"""Public regressions run with no network, datasets, model accounts or EDA binaries."""

import math, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11 import (
    archive,
    curves,
    diagnostics,
    evidence,
    placement,
    rca,
    refresh,
    vendor,
    wafer,
)
from v11.core import R, D, read


class Evidence(unittest.TestCase):
    def test_all_p1_once(self):
        r = evidence.inventory()
        self.assertEqual(len(r["pending_p1"]), 11)
        self.assertEqual(r["pending_all"], 78)
        self.assertIn("B109", r["pending_p1"])
        self.assertIn("B111", r["pending_p1"])

    def test_frozen_scopes(self):
        r = evidence.verify()
        self.assertIs(r["rankable"], False)
        self.assertEqual(r["enterprise"], "pending")

    def test_missing_vendors_stay_missing(self):
        raw = read(R / "pilot.json")
        raw["providers"]["GLM"] = {}
        with self.assertRaises(ValueError):
            evidence.audit_pilot(read(D / "protocol.json"), raw)

    def test_no_budget_drift(self):
        raw = read(R / "pilot.json")
        raw["providers"]["OpenAI"]["wafer"]["tokens"] = 64001
        with self.assertRaises(ValueError):
            evidence.audit_pilot(read(D / "protocol.json"), raw)


class Measurements(unittest.TestCase):
    def test_no_target_in_training(self):
        by = {"a": [[0.1, 0.3, 101]], "b": [[0.1, 0.3, 999]]}
        x, y = curves.split(by, "b")
        self.assertEqual(x, [[[0.1, 0.3, 101]]])
        self.assertEqual(y, by["b"])

    def test_platforms_have_equal_weight(self):
        y = [
            ["DDR5-x", [[10, True, False]]],
            ["DDR5-y", [[10, True, False]] * 3],
            ["HBM2-z", [[20, True, True]]],
        ]
        self.assertEqual(
            curves.score(y, [[8], [10] * 3, [18]])["macro_mae_ns"]["DDR5"]["all"], 1
        )

    def test_nonfinite_missing_and_type(self):
        y = [["DDR5-x", [[10, True, False]]], ["HBM2-z", [[20, True, True]]]]
        for p in [
            [],
            [[1]],
            [[1, 2], [1]],
            [[True], [2]],
            [[0], [1]],
            [[math.nan], [2]],
            [[math.inf], [2]],
        ]:
            with self.assertRaises(ValueError):
                curves.score(y, p)

    def test_pairing_is_invariant_to_latency(self):
        a = [(10, 0.1, 3), (10, 0.1, 9), (50, 0.8, 9)]
        b = [(10, 0.11, 5), (50, 0.7, 9)]
        self.assertEqual(diagnostics.pair(a, b), [(0, 0)])
        self.assertEqual(diagnostics.pair(a, [(10, 0.11, 9)]), [(0, 0)])

    def test_macro_recall_penalizes_majority(self):
        y = [list(range(9)) + [0] * 200]
        r = wafer.score(y, [[0] * 209])
        self.assertAlmostEqual(r["balanced_accuracy"], 1 / 9)
        self.assertGreater(r["accuracy"], 0.96)
        for invalid in [-1, 9, None, False, 1.0]:
            with self.assertRaises(ValueError):
                wafer.score(y, [[invalid] * 209])

    def test_wafer_censoring_is_reported(self):
        a = read(R / "wafer.json")["audit"]
        self.assertEqual(a["shared_raw"], 12502)
        self.assertLess(
            a["position_holdout_unique"]["lots"], a["position_holdout_raw"]["lots"]
        )
        self.assertEqual(sum(a["labels"].values()), 811457)


class Protocol(unittest.TestCase):
    def test_scope_changes_between_products(self):
        def boundary(f, d, r):
            return {key: edge for key, h, t, edge in refresh.matrix(f, d, r)}

        d = boundary("DDR5", 16, 4800)
        self.assertEqual(d["same_index_other_group"], d["same"])
        self.assertEqual(d["same"], 312)
        h = boundary("HBM2", 4, 2400)
        self.assertEqual(h["same_index_other_group"], h["other_index"])
        self.assertEqual(h["other_index"], 10)
        self.assertEqual(h["two_refresh_second_bank"], 251)
        self.assertIsNone(h["other_pc"])

    def test_off_by_one_and_masking(self):
        s = read(R / "refresh.json")["summary"]
        self.assertEqual(s["naive_disagreements"], 147)
        self.assertEqual(s["mutation_observations"]["unchanged"], 210)
        self.assertEqual(s["mutation_observations"]["prefix_blocked"], 36)

    def test_temperature_and_refresh_credit(self):
        gaps = [3900000 + 416, 3900000 - 416] + [3900000] * 6
        self.assertTrue(vendor.check(4800, "1", 85, gaps)["average_ok"])
        self.assertFalse(vendor.check(4800, "1", 86, gaps)["average_ok"])
        self.assertFalse(vendor.check(4800, "sb", 86, [243751] * 8)["average_ok"])
        with self.assertRaises(ValueError):
            vendor.check(4800, "1", 96, gaps)


class Upstream(unittest.TestCase):
    def test_no_free_pass_on_touching_limits(self):
        self.assertTrue(archive.judge("gain >= 3.2 dB", 3.2))
        self.assertFalse(archive.judge("gain > 3.2 dB", 3.2))
        with self.assertRaises(ValueError):
            archive.judge("gain > 3.2 dB", True)

    def test_overlap_gates_length(self):
        m = {"a": (2, 2), "b": (2, 2)}

        def s(x):
            return placement.score(
                m, (4, 2), [["a", "b"]], 1, {"a": (0, 0), "b": (x, 0)}
            )

        self.assertEqual(s(2)["macro_center_hpwl_um"], 2)
        self.assertIsNone(s(1)["macro_center_hpwl_um"])
        self.assertIsNone(s(3)["macro_center_hpwl_um"])
        with self.assertRaises(ValueError):
            s(True)

    def test_vacuity(self):
        row = read(R / "timing.json")["rows"]["addr_calcu_pipe"]
        self.assertEqual(row["guard_control"], "pass")
        self.assertEqual(row["extended_control"], "counterexample")

    def test_indeterminate_route(self):
        self.assertEqual(
            rca.diagnose([2, [[0, 0, 0]] * 8 + [[1, 1, 1]] * 8]), "insufficient"
        )
        self.assertEqual(rca.diagnose([0, [[4, -2, None, 2]] * 7]), "insufficient")
        self.assertGreater(
            rca.replay()["controls"]["single_stage"]["false_attribution"], 0
        )
        with self.assertRaises(ValueError):
            rca.score(["none"], ["invalid"])

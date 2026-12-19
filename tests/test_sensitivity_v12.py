"""The exploratory checks use public panel records only."""

import sys
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import read
from v12 import sensitivity as s
from v12.statistics12 import flip


class Sensitivity(unittest.TestCase):
    def test_granularity_exact_enumeration(self):
        for n in range(8):
            self.assertEqual(s.p_floor(n), flip([1] * n + [0, 0]))
        self.assertEqual(s.p_floor(4), Fraction(1, 8))
        self.assertEqual(s.first_rejection_count(1), 6)
        self.assertEqual(s.first_rejection_count(3), 7)
        self.assertGreater(3 * s.p_floor(6), Fraction(1, 20))
        self.assertLessEqual(3 * s.p_floor(7), Fraction(1, 20))
        for n in (-1, False, 1.5):
            with self.assertRaises(ValueError):
                s.p_floor(n)

    def test_weighting_direction_and_deletion(self):
        d = s.contrast([0.8, 0.5, 0.4], [0.6, 0.5, 0.5], ["A", "A", "B"])
        self.assertEqual((d["higher"], d["lower"], d["equal"]), (1, 1, 1))
        self.assertAlmostEqual(d["module_weighted_pp"], 10 / 3)
        self.assertEqual(d["equal_vendor_pp"], 0)
        self.assertEqual(d["omit_vendor_pp"], {"A": -10, "B": 10})
        self.assertEqual(
            d["omit_one_module_pp"], {"min": -5, "max": 10, "reversals": 1}
        )
        for left, groups in (
            ([0], ["A", "B"]),
            ([0, 1], ["A", "A"]),
            ([0, True], ["A", "B"]),
            ([0, float("nan")], ["A", "B"]),
        ):
            with self.assertRaises(ValueError):
                s.contrast(left, [0, 1], groups)

    def test_spread_thresholds_and_ties(self):
        d = s.dispersion([[1, 1, 1, 0], [1, Fraction(99, 100), Fraction(95, 100), 0]])
        self.assertEqual(
            (d["exact_score_ties"], d["spread_at_least_1pp"], d["spread_at_least_5pp"]),
            (2, 2, 1),
        )
        with self.assertRaises(ValueError):
            s.dispersion([[1, 0], [1]])

    def test_public_report(self):
        report = s.report()
        self.assertEqual(report, read(s.R / "sensitivity.json"))
        self.assertTrue(report["post_hoc"])
        self.assertFalse(report["rankable"])
        for k in ("repair", "refresh", "swap"):
            self.assertEqual(report["dispersion"][k]["exact_score_ties"], 48)
        self.assertEqual(report["dispersion"]["swap"]["all_zero"], 7)
        bank = report["dispersion"]["bank"]
        self.assertEqual(
            (
                bank["spread_positive"],
                bank["spread_at_least_1pp"],
                bank["spread_at_least_5pp"],
            ),
            (15, 11, 3),
        )
        for p in report["pairs"]:
            self.assertEqual(p["nonzero_tasks"], ["bank"])
            self.assertEqual(p["p_floor_given_nonzero_count"], p["observed_p"])
        v = report["bank"]["versus_control"]["gpt-6.3-astra"]
        self.assertEqual((v["higher"], v["lower"], v["equal"]), (3, 3, 23))
        self.assertEqual(v["omit_one_module_pp"]["reversals"], 2)
        self.assertLess(v["omit_vendor_pp"]["A"], 0)
        self.assertGreater(v["module_weighted_pp"], 0)

    def test_omitted_prediction_rejected(self):
        def clipped(path):
            doc = read(path)
            if path == s.R / "bank.json":
                doc["predictions"]["gpt-6.3-astra"].pop()
            return doc

        with (
            patch.object(s, "read", side_effect=clipped),
            self.assertRaises(ValueError),
        ):
            s.report()

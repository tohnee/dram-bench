"""Artificial receipts exercise import only."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [str(Path("tools").resolve()), str(Path("tests").resolve())]
from test_v18_arms import Trial
from v18 import arms
from v19 import field


class Audit(unittest.TestCase):
    def prepare(self, family):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        a = Trial(Path(d.name), product=family)
        return a

    def run_trial(self, a):
        a.enroll()
        a.decide()
        a.lock_actions()
        return field.audit(*a.close())

    def test_independent_denominators(self):
        for product in ("DDR5", "HBM3", "HBM4"):
            r = self.run_trial(self.prepare(product))
            self.assertFalse(r["production_authority"])
            self.assertEqual(r["enterprise"], "pending")
            c = r["denominators"][product]
            self.assertEqual(
                (
                    c["at_risk"],
                    c["confirmed_failures"],
                    c["valid_negatives"],
                    c["unknown"],
                ),
                (4, 2, 2, 0),
            )
            self.assertEqual(c["first_risk"]["at_risk"], 3)
            self.assertEqual(c["lots"], 4)
            self.assertEqual(c["lineages"], 3)
            self.assertEqual(set(c["by_arm"]), set(arms.ROLES))
            self.assertEqual(
                c["by_arm"]["senior"]["miss_given_failed_component"]["observed"], [1, 1]
            )
            self.assertGreater(
                c["by_arm"]["current_rule"]["miss_given_failed_component"]["iid_upper"],
                0.9,
            )
            self.assertLess(r["tail"], 0.05 / 8)
            self.assertNotIn("lotd1", str(r))

    def test_short_followup_not_clear(self):
        a = self.prepare("HBM3")
        a.c.followup[3].update(stop_hour=a.c.t + 4, complete=False)
        c = self.run_trial(a)["denominators"]["HBM3"]
        self.assertEqual((c["unknown"], c["valid_negatives"]), (1, 1))
        self.assertEqual(
            c["by_arm"]["senior"]["escape_given_released_component"]["worst_case"],
            [2, 2],
        )

    def test_missing_commitment(self):
        a = self.prepare("DDR5")
        a.enroll()
        a.decide()
        a.lock_actions()
        pins = list(a.close())
        pins[4] = "0" * 64
        with self.assertRaises(ValueError):
            field.audit(*pins)

    def test_public_null(self):
        self.assertTrue(all(v is None for v in field.status()["denominators"].values()))

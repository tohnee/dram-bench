"""Separate first-token sanity checks from program delivery."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v19 import offline, panel


class Local(unittest.TestCase):
    def test_counterbalance(self):
        q, key = offline.batch(23)
        self.assertEqual(len(q), 80)
        self.assertEqual({p["id"] for p in q}, set(key))
        self.assertTrue(all(set(r) == {"id", "prompt"} for r in q))
        for answer, count in [
            ({k: v["target"] for k, v in key.items()}, 4),
            (dict.fromkeys(key, "A"), 0),
        ]:
            for a in offline.metrics(key, answer).values():
                self.assertEqual(a["all_four"], count)
                self.assertEqual(a["n"], 16)
        with self.assertRaises(ValueError):
            offline.metrics(key, {})
        self.assertFalse(hasattr(panel, "submit"))

    def test_no_inputs_in_release(self):
        _, key = offline.batch(456)
        for a in offline.metrics(key, dict.fromkeys(key, "B")).values():
            self.assertNotIn("target", a)
            self.assertEqual(a["correct"], 8)

    def test_margin_audit(self):
        from v19 import polarity

        _, key = offline.batch(654)
        margin = {i: 1.2 if r["target"] == "A" else 1.0 for i, r in key.items()}
        z = polarity.diagnostic(key, margin)
        self.assertEqual(
            (z["a"], z["directed"], z["ordered"], z["both"]), (80, 40, 20, 20)
        )
        z = polarity.diagnostic(key, dict.fromkeys(key, 1))
        self.assertEqual((z["ordered"], z["ties"], z["directed"]), (0, 20, 0))

"""Blind-prefix and cost accounting controls."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import read
from v16 import active


class Active(unittest.TestCase):
    def test_unpaid_evidence_and_truth_are_invisible(self):
        seen = []

        def policy(bits, left):
            seen.append((bits, left))
            return "buy" if not bits else "release"

        # A suffix with corrupt data would fail if accessed. Only the purchased prefix is read.
        def trial(next_readings):
            return active.score(policy, 3, [(10, [9, None, None], next_readings)])

        first = trial([11] * 5)
        second = trial([9] * 5)
        self.assertEqual(seen, [((), 3), ((0,), 2)] * 2)
        self.assertEqual(first["decisions_sha256"], second["decisions_sha256"])
        self.assertEqual((first["purchases"], first["measured_kernel_ns"]), (1, 9))
        self.assertEqual((first["risk_released"], second["risk_released"]), (1, 0))

    def test_conflict_and_cost_cap(self):
        row = [10, 11, 20]
        call = lambda n: active.play(active.adaptive, n, 10, row)
        self.assertEqual(
            call(2), {"action": "defer", "spent": 2, "ns": 21, "conflict": True}
        )
        self.assertEqual(
            call(3), {"action": "hold", "spent": 3, "ns": 41, "conflict": True}
        )
        self.assertEqual(
            active.play(active.adaptive, 5, 10, [10, 10])["action"], "release"
        )

    def test_invalid_action_and_overrun(self):
        for a in ["buy", "bid", True, 1, None]:
            with self.assertRaises(ValueError):
                active.play(lambda b, left, action=a: action, 0, 1, [2])
        for n in [-1, True, 6]:
            with self.assertRaises(ValueError):
                active.play(active.adaptive, n, 1, [2])

    def test_bad_pairing_or_ambiguous_errors(self):
        for col, value in [(0, 1), (2, 123), (4, [3] * 4), (5, 1)]:
            rows = read(active.RAW)["records"]
            rows[0][col] = value
            with self.assertRaises(ValueError):
                active.panel(rows)
        rows = read(active.RAW)["records"]
        rows[0][1] = rows[1][1]
        with self.assertRaises(ValueError):
            active.panel(rows)

    def test_accounting(self):
        self.assertFalse(active.verify()["rankable"])
        rows = active.replay()["strategies"]
        self.assertIsNone(rows["defer_all"]["risk_released"])
        self.assertEqual(rows["always_release"]["miss_bad"], 1)
        for r in rows.values():
            self.assertEqual(sum(r["cells"].values()), 72)
            self.assertEqual(r["positive"] + r["no_anomaly"], 72)
            self.assertLessEqual(r["purchases"], 72 * r["budget_each"])
            self.assertEqual(
                r["purchases"], sum(i * n for i, n in enumerate(r["spent_histogram"]))
            )
            self.assertEqual(r["positive"], 32)


if __name__ == "__main__":
    unittest.main()

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
from v6.field import DAY
from v11.core import read
from v17 import audit, field, replay, replica, snapshot, source


class Forecast(unittest.TestCase):
    def test_boundary(self):
        h = [{"id": str(i), "t": 100} for i in range(4)]
        x = field.attach(
            h, {"0": 99, "1": 100, "2": 100 + 60 * DAY - 1, "3": 100 + 60 * DAY}
        )
        self.assertEqual([(r["i"], r["y"]) for r in x], [(1, 1), (2, 1), (3, 0)])
        with self.assertRaises(ValueError):
            field.attach(h + h, {})

    def test_no_future_features(self):
        def obs(t, cell):
            return t, 1, 2, 3, 4, cell, 6, 7

        x = [obs(0, 6), obs(10, 6), obs(DAY - 1, 4)]
        q = source.features(x, DAY)
        self.assertEqual(q, source.features([obs(-1, 7), *x, obs(DAY, 8)], DAY))
        self.assertEqual(q, [3, 2, 1, 1, 2, 2, 1, 1, 0, 1, 1])

    def test_alarm_tie(self):
        q = field.quota([2, 2, 2, 1], [1, 1, 0, 0], 2)
        self.assertEqual(q["hit_range"], [1, 2])
        self.assertEqual(q["hits"], 4 / 3)
        self.assertIsNone(field.quota([0], [0], 0)["AP"])

    def test_empty_risk_and_unobserved(self):
        rows = [{"y": 1, "tail": False}, {"y": 0, "tail": False}]
        d = field.loss([1, 1], rows)
        self.assertIsNone(d["risk"])
        d = field.loss([1 / 101, 0], rows)
        self.assertEqual((d["risk"], d["silent_upper"]), (0.5, 1))
        audit.validate_fixed(d, 2, 1)
        for k, v in (("Brier", 0), ("silent_upper", 0.5), ("unconfirmed_release", 2)):
            with self.assertRaises(ValueError):
                audit.validate_fixed({**d, k: v}, 2, 1)

    def test_maturity_and_serial(self):
        dev = [{"t": 0, "id": "a", "x": [1], "y": 1}]
        query = [
            {"id": k, "t": t, "x": [1]} for k, t in enumerate([60 * DAY, 60 * DAY - 1])
        ]
        self.assertEqual(replica.calibrate(dev, query), ([2 / 101, 0.01], 1))
        with self.assertRaises(ValueError):
            replica.calibrate(dev, dev)

    def test_online_budget(self):
        a = [{"t": i, "y": int(i == 19), "tail": True} for i in range(39)]
        for f in (replica.online, replay.rolling):
            self.assertEqual(f(a, [0] * 39)["review"], 0)
            s = f(a, list(range(39)))
            self.assertEqual(s["review"], 1)
            self.assertEqual(s["hits"], 1)
            self.assertEqual(f(a[:19], list(range(19)))["review"], 0)

    def test_measured_cost(self):
        y = [{"y": 1, "tail": False}, {"y": 0, "tail": True}]
        d = field.loss([0, 0], y)
        self.assertEqual(d["net"], -99 / 2)
        with self.assertRaises(ValueError):
            field.loss([True, 0], y)

    def test_invalid_predictions(self):
        for left, right in (([True], [True]), ([1], [0]), ([2], [2]), ([], [])):
            with patch.object(
                snapshot,
                "guest",
                side_effect=[{"outputs": [left]}, {"outputs": [right]}],
            ):
                self.assertIsNone(snapshot.predict("function solve(){}", [{"x": []}]))

    def test_unverified_sessions(self):
        meta = read(field.PRED)
        audit.receipts(meta, source.ASSETS)
        for k, v in [
            ("credits", True),
            ("ordinary", False),
            ("round", 2),
            ("start_ns", meta["locked_ns"]),
        ]:
            candidate = copy.deepcopy(meta)
            candidate["records"]["0-gpt-6.3-astra"]["request"][k] = v
            with self.assertRaises(ValueError):
                audit.receipts(candidate, source.ASSETS)
        a, b = list(meta["records"].values())[:2]
        a["receipt"] = b["receipt"]
        with self.assertRaises(ValueError):
            audit.receipts(meta, source.ASSETS)

    def test_dropped_candidate(self):
        m = read(replica.STAMP)
        m["records"]["unknown"] = m["records"].pop("0-gpt-6.3-astra")
        with self.assertRaises(ValueError):
            audit.receipts(m, source.SECOND, read(field.PRED))

    def test_coupon_reuse(self):
        a = read("results/v17/secondary.json")
        params = (a["n"], a["positives"], True)
        q = a["queue_replica"]
        audit.validate(a["methods"], q, *params)
        q["count"]["review"] = a["n"]
        with self.assertRaises(ValueError):
            audit.validate(a["methods"], q, *params)

    def test_no_shared_bytes(self):
        a = read(source.ASSETS)["ranges"]
        b = read(source.SECOND)["ranges"]
        self.assertEqual((len(a), len(b)), (32, 16))
        for i, n, _ in a:
            for j, m, _ in b:
                self.assertTrue(i + n <= j or j + m <= i)

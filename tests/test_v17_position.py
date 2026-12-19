"""Public aggregate checks and invented log tuples, never private serials."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v17 import position as p


def sample(times):
    header = [
        "BankId",
        "BankgroupId",
        "Capacity",
        "ChannelId",
        "ColumnId",
        "CpuId",
        "DimmId",
        "FrequencyMHz",
        "LogTime",
    ] + ["unused"] * 15
    lines = [",".join(header)]
    obs = []
    t = p.source.DAY
    for h, channel in times:
        r = ["1"] * 24
        r[8], r[3] = str(h), str(channel)
        lines.append(",".join(r))
        if h < t:
            obs.append((h, *["1"] * 7))
    return ("\n".join(lines) + "\n").encode(), {
        "x": p.source.features(obs, t),
        "tail": max(h for h, c in times) >= 61 * t,
        "t": t,
    }


class Position(unittest.TestCase):
    def test_public(self):
        report = p.verify()
        self.assertFalse(report["rankable"])
        self.assertEqual(report["primary"]["address_collision"], 411)
        self.assertEqual(report["replica"]["multi_position"], 245)

    def test_same_location_recurrence(self):
        x = p.inspect(*sample([(0, 1), (1, 1)]))
        self.assertFalse(x["multi"])
        self.assertFalse(x["address_collision"])
        self.assertEqual(x["peak_with_position"], 2)

    def test_shared_address_different_channels(self):
        x = p.inspect(*sample([(0, 1), (1, 2)]))
        self.assertTrue(x["multi"] and x["bank_collision"] and x["address_collision"])
        self.assertTrue(x["peak_overcount"])
        self.assertEqual(x["distinct_with_position"], 2)
        self.assertEqual(x["peak_with_position"], 1)

    def test_future_channel_cannot_enter_baseline(self):
        x = p.inspect(*sample([(0, 1), (p.source.DAY, 2), (62 * p.source.DAY, 3)]))
        self.assertFalse(x["multi"])
        self.assertTrue(x["later_additional"])
        self.assertFalse(x["address_collision"])

    def test_unknown_channel(self):
        with self.assertRaises(ValueError):
            p.inspect(*sample([(0, "NA")]))

    def test_mismatched_features(self):
        raw, r = sample([(0, 1), (1, 2)])
        r["x"][4] = 2
        with self.assertRaises(ValueError):
            p.inspect(raw, r)

    def test_false_zero(self):
        self.assertIsNone(p.group([])["rate"])

    def test_tampered_outcomes(self):
        report = p.read(p.RESULT)
        report["panels"]["primary"]["first_day"]["single"]["registered"] += 1
        with self.assertRaises(ValueError):
            p.validate(report)

    def test_tampered_scores(self):
        report = p.read(p.RESULT)
        report["panels"]["replica"]["exploratory_5pct"]["distinct_original"]["hits"] = 9
        with self.assertRaises(ValueError):
            p.validate(report)

"""Queue invariants, chronological negatives, capped costs and matched event sensitivities."""

import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v6.field import DAY, END
from v11.core import read, sha
from v18 import audit, field, queue, sensitivity, source, trial


def keys(n):
    return [(sha(str(i).encode()), DAY * (i // 8 + 1)) for i in range(n)]


def raw(observations):
    header = [
        "BankId",
        "BankgroupId",
        "X",
        "ChannelId",
        "ColumnId",
        "CpuId",
        "DimmId",
        "Z",
        "LogTime",
        "A",
        "B",
        "C",
        "D",
        "E",
        "PN",
        "RankId",
        "F",
        "G",
        "RowId",
        "H",
        "deviceID",
        "error_type_full_name",
        "memory_type",
        "region",
    ]
    rows = [",".join(header)]
    for t, pos, pn in observations:
        r = ["0"] * 24
        r[8] = str(t)
        r[3] = str(pos)
        r[14] = pn
        rows.append(",".join(r))
    return ("\n".join(rows) + "\n").encode()


class Exposure(unittest.TestCase):
    def test_lock(self):
        self.assertEqual(trial.check(), read(sensitivity.CUSTODY)["plan"])
        self.assertEqual(len(list(source.segments())), 112)

    def test_history_is_strict(self):
        t = 101 * DAY + 1
        a = [(t + 1, 0, "p"), (t, 0, "p"), (t + DAY - 1, 1, "p")]
        x = source.reduce(raw(a))
        y = source.reduce(raw(a + [(t + DAY, 8, "other"), (t + 68 * DAY, 5, "z")]))
        self.assertEqual(x["x"], y["x"])
        self.assertNotEqual(x["tail"], y["tail"])
        self.assertEqual(x["t"], 103 * DAY)
        self.assertEqual(x["x"], [3, 2, 2, 2, 2, 2, 1, 1, 0, 2, 1, 2, 2, 2, 2, 1, 1439])

    def test_calendar_and_ambiguity(self):
        t = END - 61 * DAY
        self.assertEqual(source.reduce(raw([(t, 0, "p")]))["t"], END - 60 * DAY)
        self.assertEqual(source.reduce(raw([(t + 1, 0, "p")])), {"reason": "late"})
        self.assertEqual(
            source.reduce(raw([(t, 0, "p"), (t + 1, 0, "q")])), {"reason": "ambiguous"}
        )

    def test_alarm_endpoints(self):
        data = [{"id": str(i), "t": DAY} for i in range(4)]
        linked = field.field.attach(
            data, {"0": DAY - 1, "1": DAY, "2": 61 * DAY - 1, "3": 61 * DAY}
        )
        self.assertEqual([r["lead"] for r in linked], [0, 60 * DAY - 1, None])

    def test_holdout_by_part(self):
        r = [
            {"part": k, "t": field.field.MARCH - j, "x": [0] * 11 + [j + 1]}
            for j, k in enumerate(["held", "seen"])
        ]
        p = field.groups(r, {"seen"})
        for name in ("late", "single_position", "new_part"):
            self.assertEqual(p[name], [r[0]])
        self.assertIsNone(field.panel([], {})["parts"])


class EqualCost(unittest.TestCase):
    def test_no_future_or_borrowing(self):
        s = keys(104)
        z = list(range(len(s)))
        taken = queue.schedule(s, z)
        self.assertEqual(len(taken), 5)
        for n in range(8, len(s), 8):
            expected = queue.schedule(s[:n], z[:n])
            self.assertEqual(len(expected), n // 20)
            self.assertEqual(taken & set(range(n)), expected)
            self.assertEqual(
                queue.schedule(s, z[:n] + [9999] * (len(s) - n)) & set(range(n)),
                expected,
            )

    def test_tie_order(self):
        s = keys(100)
        v = [0] * 100
        a = queue.schedule(s, v)
        b = queue.schedule(s[::-1], v)
        self.assertEqual(a, {99 - j for j in b})

    def test_invalid_inputs(self):
        s = keys(2)
        for bad, score, pct in [
            (s * 2, [0] * 4, 5),
            (s, [0], 5),
            (s, [1, False], 5),
            (s, [1, float("nan")], 5),
            (s, [1, 2], True),
            (s, [1, 2], 101),
            ([(s[0][0], 1)], [1], 5),
        ]:
            with self.assertRaises(ValueError):
                queue.schedule(bad, score, pct)

    def test_cost_and_time(self):
        r = [{"lead": h, "tail": False} for h in (0, 7 * DAY, None, None, 30 * DAY)]
        a = queue.outcomes(r, {1, 2})
        self.assertEqual((a["miss_rate"], a["escape_rate"]), (2 / 3, 2 / 3))
        self.assertEqual(a["stress_escape"], 1)
        self.assertEqual(a["median_days_detected"], 7)
        self.assertEqual(a["lead_days_per_alarm"], 7 / 3)
        self.assertEqual(a["warning_counts"], {"1": 1, "7": 1, "30": 0})
        self.assertIsNone(queue.outcomes(r, set(range(5)))["escape_rate"])
        self.assertIsNone(queue.outcomes(r[2:4], set())["miss_rate"])

    def test_miss_and_residual_have_different_denominators(self):
        a = queue.outcomes(
            [{"lead": h, "tail": True} for h in [1, 2, None, None, None, None]], {0, 2}
        )
        self.assertEqual((a["miss_rate"], a["escape_rate"]), (0.5, 0.25))
        for bad in (True, -1, 60 * DAY):
            with self.assertRaises(ValueError):
                queue.outcomes([{"lead": bad, "tail": True}], {0})

    def test_capacity_ceiling(self):
        r = [
            {"lead": DAY * 10 if i in (0, 20, 21) else None, "t": t}
            for i, (_, t) in enumerate(keys(24))
        ]
        q = queue.opportunity(r)
        self.assertEqual(q["alarms_no_slots"], 1)
        self.assertEqual((q["max_hit"], q["max_week"]), (1, 1))
        self.assertEqual(q["random_week"], 0.25)

    def test_compare_matched(self):
        r = [{"lead": h} for h in (0, 7 * DAY, None, 30 * DAY)]
        t = queue.compare(r, {0, 1}, {1, 3})
        self.assertEqual(t["changed_reviews"], 1)
        self.assertEqual(
            t["ge7"], {"both": 1, "only_candidate": 0, "only_control": 1, "neither": 0}
        )

    def test_flip_matches_enumeration(self):
        for d in ([], [0], [-1, 3, 4, 1, -3], [1] * 7):
            s = list(itertools.product((-1, 1), repeat=len(d)))
            exceed = sum(
                abs(sum(x * y for x, y in zip(d, v))) >= abs(sum(d)) for v in s
            )
            self.assertEqual(sensitivity.flip(d)["p"], exceed / len(s))

    def test_clustering_keeps_sessions_together(self):
        selected = {k: {0} for k in audit.KEYS}
        selected["count"] = set()
        q = sensitivity.contrast([{"t": 0, "part": "one", "lead": 10 * DAY}], selected)
        for axis in ("t", "part"):
            entry = q[axis][trial.CONFIGS[0] + " minus count"]
            self.assertEqual(
                (entry["discordant_groups"], entry["p"], entry["net_votes"]), (1, 1, 3)
            )

    def test_holm(self):
        table = {str(i): {"p": p} for i, p in enumerate((0.03, 0.028, 0.001))}
        sensitivity.correct(table)
        self.assertEqual([v["holm"] for v in table.values()], [0.056, 0.056, 0.003])

    def test_proof_rejects_inflation(self):
        rows = [
            {
                "t": t,
                "id": key,
                "part": "p",
                "region": "r",
                "x": [1] * 17,
                "tail": True,
                "y": int(i == 0),
                "lead": DAY * 9 if i == 0 else None,
            }
            for i, (key, t) in enumerate(keys(50))
        ]
        p = field.panel(rows, {})
        audit.check_panel(p, set())
        cost = p["methods"]["count"]["costs"]["5"]
        for k in ("hit", "review", "released", "miss_rate", "lead_days_per_alarm"):
            before = cost[k]
            cost[k] = 999
            with self.assertRaises(ValueError):
                audit.check_panel(p, set())
            cost[k] = before

    def test_published_receipts(self):
        meta = read(field.STAMP)
        lock = read(sensitivity.CUSTODY)
        audit.receipts(meta, lock)
        for name in ("raw", "receipt", "function"):
            r = meta["records"][next(iter(audit.KEYS))]
            before = r[name]
            r[name] = "0" * 64
            with self.assertRaises(ValueError):
                audit.receipts(meta, lock)
            r[name] = before
        lock["time_ns"] = meta["locked_ns"]
        with self.assertRaises(ValueError):
            audit.receipts(meta, lock)

    def test_published_panels(self):
        self.assertGreater(audit.verify()["n"], 0)

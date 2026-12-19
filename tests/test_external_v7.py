import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


class External(unittest.TestCase):
    def setUp(self):
        from v7 import external

        self.x = external

    def test_chip_then_workload(self):
        g = {"a": [10.0, 20.0], "b": [40.0]}
        p = {"a": 10, "b": 60}
        score = self.x.power_grade(g, p)
        self.assertAlmostEqual(score["macro_mape_pct"], 37.5)
        self.assertEqual(score["measurements"], 3)
        for wrong in (
            {"a": True, "b": 60},
            {"b": 10},
            {**p, "x": 0},
            {**p, "a": float("nan")},
        ):
            with self.assertRaises(ValueError):
                self.x.power_grade(g, wrong)

    def test_wafer_holdout(self):
        rows = []
        for i in range(2):
            for x, y in [(0, 0), (19000, 0), (-19000, 0)]:
                rows.append(
                    {
                        "experiment_key": f"2024-08-0{i+1}_01",
                        "lot_number": 7 + i,
                        "X": x,
                        "Y": y,
                        "si_etch": 5 + x / 19000 + i,
                    }
                )
        pub, gold = self.x.etch_split(rows)
        self.assertEqual(len(gold), 1)
        k = next(iter(gold))
        self.assertEqual(pub[k]["visible"], [[0, 0, 6]])
        self.assertEqual(pub[k]["locations"], [[-19000, 0], [19000, 0]])
        self.assertEqual(self.x.etch_grade(gold, {k: [6, 6]})["mae"], 1)
        with self.assertRaises(ValueError):
            self.x.etch_grade(gold, {k: [6]})
        with self.assertRaises(ValueError):
            self.x.etch_split(rows + rows[-1:])

    def test_relabel_content(self):
        q = {
            "id": "src",
            "question": "q",
            "options": {"A": "a", "B": "b", "C": "c", "D": "d"},
            "answer": ["A", "D"],
        }
        pub, gold = self.x.shuffle_semi([q], 13)
        self.assertEqual(len(pub), 2)
        self.assertNotIn("src", str(pub))
        pred = {
            k: "".join(i for i, t in r["options"].items() if t in "ad")
            for k, r in pub.items()
        }
        self.assertEqual(self.x.semi_grade(gold, pred)["both"], 1)
        pred.pop(next(iter(pub)))
        self.assertEqual(self.x.semi_grade(gold, pred)["both"], 0)

    def test_dram_histogram(self):
        data = {
            "0": {
                "num_reads_done": 3,
                "num_cycles": 100,
                "average_bandwidth": 1.92,
                "read_latency": {"10": 1, "25": 2},
            }
        }
        self.assertEqual(self.x.latency(data, 3, 100, 1)["mean_cycles"], 20)
        data["0"]["read_latency"]["10"] = 2
        with self.assertRaises(ValueError):
            self.x.latency(data, 3, 100, 1)

    def test_no_dropped_responses_or_clock_reversal(self):
        transactions = [(0, 32), (1, 32)]
        stages = [
            (t, i, p)
            for i in range(2)
            for t, p in enumerate(["BEGIN_REQ", "END_REQ", "BEGIN_RESP", "END_RESP"])
        ]
        self.assertEqual(self.x.transport(transactions, stages, 2)["bytes"], 64)
        for bad in (
            stages[:-1],
            stages + stages[:1],
            [*stages[:-1], (0, 1, "END_RESP")],
        ):
            with self.assertRaises(ValueError):
                self.x.transport(transactions, bad, 2)

    def test_protocol_requires_all_points(self):
        data = {"x": [False, True, True]}
        for wrong in (
            {"x": [0, 1, 1]},
            {"x": [False, True]},
            {"z": [True, True, False]},
        ):
            with self.assertRaises(ValueError):
                self.x.command_grade(data, wrong)
        self.assertEqual(self.x.command_grade(data, {})["missing"], 1)
        self.assertEqual(self.x.command_grade(data, {"x": [True] * 3})["unsafe"], 1)

    def test_hbm_stack_constrained_tradeoffs(self):
        rows = {
            str(i): {
                "capacity_gbytes": 16,
                "worst_power_w": power,
                "worst_latency_ns": 64,
                "bw_gbytes": bw,
                "dies": 8,
            }
            for i, (power, bw) in enumerate(
                [(26, 400), (37, 800), (21, 240), (30, 400)]
            )
        }
        constraints = {"min_GB": 16, "max_ns": 70, "max_dies": 8, "max_watts": 30}
        self.assertEqual(self.x.choose(rows, constraints), ["0"])
        self.assertEqual(self.x.choose(rows, {**constraints, "min_GB": 17}), [])

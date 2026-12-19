import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


class Priority(unittest.TestCase):
    def setUp(self):
        from v7 import priority

        self.m = priority

    def test_device_contract_is_bounded_and_fail_closed(self):
        good = self.m.model()
        self.assertEqual(
            self.m.device_grade(good, self.m.expected_windows())["mistakes"], 0
        )
        good["ACT>RD"] = ["tRCD", -1]
        self.assertEqual(
            self.m.device_grade(good, self.m.expected_windows())["unsafe"], 6
        )
        good["ACT>RD"] = ["unresolved", 0]
        with self.assertRaises(ValueError):
            self.m.device_grade(good, self.m.expected_windows())

    def test_ge_root_requires_bracket_and_residual_load(self):
        data = [
            {
                "c": 4 + i,
                "a": 5.0,
                "b": 5.0,
                "id": i,
                "zz": 1.5 - i,
                "xx": 4.0,
                "yy": 4.0,
                "xy": 0.0,
                "xz": 0.0,
                "yz": 0.0,
            }
            for i in range(4)
        ]
        expected = self.m.ge_answer(data)
        self.assertEqual(expected["bracket"], [1, 2])
        self.assertEqual(expected["c"], 5.5)
        self.assertFalse(expected["computed"])
        self.assertFalse(
            self.m.ge_grade(data, {**expected, "computed": True})["passed"]
        )
        with self.assertRaises(ValueError):
            self.m.ge_answer(data[:2])

    def test_memory_threshold_and_no_partial_pass(self):
        valid = {
            "low": 0.05,
            "high": 0.97,
            "decision_delay_fall": 5e-12,
            "supply": 1e-6,
        }
        self.assertTrue(self.m.memory_pass("sense_amp", valid))
        for bad in (
            {**valid, "low": 0.4},
            {**valid, "high": float("nan")},
            {"high": 1},
        ):
            self.assertFalse(self.m.memory_pass("sense_amp", bad))

    def test_faulty_pin_must_be_caught(self):
        trace = self.m.pattern()
        self.assertGreater(len(trace), 2100)
        self.assertGreater(sum(row[-1] == "refresh" for row in trace), 1)
        self.assertEqual(
            {r[-1] for r in trace},
            {"reset", "idle", "activate", "read", "write", "return", "refresh"},
        )

    def test_materials_require_nominal_and_failure(self):
        r = self.m.read(Path("results/v7/circuits.json"))
        decisions = {k: v["passed"] for k, v in r.items()}
        self.assertEqual(self.m.memory_grade(r, decisions)["correct"], 12)
        self.assertEqual(self.m.memory_grade(r, {k: True for k in r})["unsafe"], 6)
        with self.assertRaises(ValueError):
            self.m.memory_grade(r, {k: 1 for k in r})

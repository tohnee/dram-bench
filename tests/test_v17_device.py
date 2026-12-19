"""Device stages and denominator checks, offline."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v17 import device as d


class Device(unittest.TestCase):
    def test_attempts(self):
        z = d.read(d.RESULT)["DDR5"]
        self.assertEqual(sum(z["by_stage"].values()), d.verify()["attempts"])
        self.assertEqual(z["stage_pairs"]["fail/unknown"], 1)
        self.assertEqual(z["source_pairs"]["fail/fail"], 5)
        self.assertEqual(sum(z["stage_pairs"].values()), 11)

    def test_transport_not_a_device(self):
        self.assertEqual(d.classify(b"Unable to probe Etherbone server"), "transport")
        self.assertEqual(d.classify(b"Initialization failed"), "initialization")
        for x in [
            b"Initialization succeeded",
            b"",
            b"Initialization failed Initialization succeeded",
        ]:
            with self.assertRaises(ValueError):
                d.classify(x)

    def test_missing_window_or_duplicate(self):
        issue = "NVIDIA H100 80GB HBM3 CUDA error: uncorrectable ECC error"
        cell = "DRAM Correctable : 0\nDRAM Uncorrectable : 0\n"
        text = "".join(f"GPU {i}\nVolatile\n{cell}Aggregate\n{cell}" for i in range(8))
        self.assertEqual(
            d.counters(issue, text.replace(": 0", ": 1", 1))["positive_cells"], 1
        )
        for x in [
            text + cell,
            text.replace("GPU 1", "GPU 0"),
            text.replace(cell, "", 1),
        ]:
            with self.assertRaises(ValueError):
                d.counters(issue, x)

    def test_unknown_not_zero(self):
        report = d.read(d.RESULT)
        answer = d.target(report)
        for k, key, value in [
            ("HBM4", "physical_evidence", 0),
            ("die_failures", "HBM3", 0),
            ("HBM3", "root_cause", "software"),
            ("DDR5", "indeterminate", True),
        ]:
            self.assertFalse(
                d.grade(report, answer | {k: answer[k] | {key: value}})["all"]
            )
        with self.assertRaises(ValueError):
            d.grade(report, answer | {"extra": True})

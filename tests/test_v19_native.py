import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v19 import native, tasks


class Engines(unittest.TestCase):
    def test_atomic_scope(self):
        s = native.boundaries()
        self.assertEqual(len(s["cells"]), 52)
        self.assertEqual(s["mutations"], 104)
        self.assertEqual(s["masked"], 2)
        self.assertIsNone(s["jedec_coverage"])
        self.assertFalse(s["certified"])

    def test_fault_witness(self):
        x = tasks.make(1, "dev")
        a = native.alternate(x)
        self.assertEqual(a["repair"], 20)
        x[0]["y"][0] = not x[0]["y"][0]
        with self.assertRaises(ValueError):
            native.alternate(
                [next(r for r in x if r["x"]["kind"] == "repair") | {"y": []}]
            )

    def test_independent_minimax(self):
        from v19.dv import simulate

        for r in tasks.make(23, "challenge"):
            x = r["x"]
            if x["kind"] != "dv":
                continue
            table = [
                {h: simulate(seq, h) for h in x["hypotheses"]} for seq in x["tests"]
            ]
            self.assertEqual(native.bottom_up(x, table), r["y"])

    def test_unknown_tasks(self):
        with self.assertRaises(ValueError):
            native.rtl([{"x": {"kind": "bank", "policy": "external"}}])

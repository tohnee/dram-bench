"""Public tests for imported evidence. Raw third-party files unnecessary."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v12 import upstream as u
from v12 import upstream_pcb as pcb
from v12 import upstream_scan as scan
from v12 import upstream_wave as wave


class TestUpstream(unittest.TestCase):
    def test_summary(self):
        self.assertEqual(u.verify(), {"pending": 8, "reviewed": 11, "partial": 3})

    def test_example_is_separate(self):
        self.assertEqual(
            [m["prediction"] for m in u.fig7()["mappings"]],
            [[570425344, 541184], [68769808384, 34832]],
        )

    def test_arc(self):
        self.assertAlmostEqual(pcb.arc((1, 0), (0, 1), (-1, 0)), math.pi)
        self.assertAlmostEqual(pcb.arc((1, 0), (-1, 0), (0, 1)), 1.5 * math.pi)
        with self.assertRaises(ValueError):
            pcb.arc((0, 0), (1, 0), (2, 0))

    def test_lane(self):
        def lane(w, s):
            return "".join(
                f'\t(segment\n\t\t(start 0 0)\n\t\t(end {v} 0)\n\t\t(net "{net}")\n\t)\n'
                for v, net in zip([w] + [1.0] * 8 + [s, 1.0], pcb.NETS, strict=True)
            )

        self.assertEqual(pcb.measure("")["gates"], {})
        self.assertEqual(
            pcb.measure(lane(2.27, 1.508))["gates"],
            {"R1": True, "R2": True, "R5": True},
        )
        self.assertEqual(
            pcb.measure(lane(2.2701, 1.5081) + '\t(via\n\t\t(net "DQ00_A")\n\t)\n')[
                "gates"
            ],
            {"R1": False, "R2": False, "R5": False},
        )

    def test_chain(self):
        gate = "SDFF_X1 a (.SI(test_si), .Q(test_so));"
        self.assertEqual(scan.chain_length(gate, False), 1)
        with self.assertRaises(ValueError):
            scan.chain_length(gate + gate, False)
        with self.assertRaises(ValueError):
            scan.chain_length(gate.replace("test_so", "missing"), False)

    def test_port_direction(self):
        self.assertEqual(
            scan.top_ports("input [1:0] a;\n output b, c;"),
            {"a[1]": "input", "a[0]": "input", "b": "output", "c": "output"},
        )

    def test_edge(self):
        ids = {"!": "clk", "%": "mem_valid"}
        vcd = "#0\n0!\n0%\n#1\n1%\n1!\n#2\n0!\n#3\n1!\n"
        self.assertEqual(wave.snapshots(ids, vcd), wave.lookup(ids, vcd))
        self.assertEqual([e[1] for e in wave.lookup(ids, vcd)], ["0", "1"])
        self.assertEqual([e[1] for e in wave.lookup(ids, vcd, True)], ["1", "1"])

    def test_stalls(self):
        self.assertEqual(
            [r["detected"] for r in wave.backpressure()], [False, True, True, True]
        )
        self.assertEqual(wave.score([{"load": 1}], [{"load": True}]), 0)
        with self.assertRaises(ValueError):
            wave.score([{"load": 1}], [])

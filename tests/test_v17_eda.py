"""Frozen controls for the public EDA tracks. Never execute candidates here."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import read
from v17 import eda, eda_axi, eda_sdc


class EDATests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = read(eda.RESULT)

    def test_inventory(self):
        summary = eda.verify(self.evidence)
        self.assertEqual(summary["B060"]["author_triples"], 22)
        self.assertEqual(summary["B060"]["top_wave"], 21)
        self.assertEqual(summary["B061"]["rejected"], 106)
        self.assertEqual(summary["B006"]["weak_kills"], 2)
        self.assertEqual(summary["B006"]["strict_kills"], 7)
        self.assertFalse(summary["rankable"])

    def test_failed_or_missing_reference(self):
        rows = deepcopy(self.evidence["iwls"])
        rows["mc"]["crg"]["periods"]["mc_clk_o"] = 3
        self.assertRaises(ValueError, eda.source_summary, rows)
        rows = deepcopy(self.evidence["iwls"])
        rows["usb_phy"]["scores"] = rows["mc"]["scores"]
        self.assertRaises(ValueError, eda.source_summary, rows)

    def test_source_not_just_frequency(self):
        a, b = self.evidence["local"]["B060"]["modes"]
        self.assertTrue(eda_sdc.clock_pass(a["edge_alias"], 0))
        self.assertFalse(eda_sdc.clock_pass(a["edge_alias"], 1))
        self.assertFalse(eda_sdc.clock_pass(b["wrong_parent"], 1))
        self.assertEqual(a["wrong_parent"]["period"], a["right"]["period"])

    def test_endpoint_specific_effect(self):
        s = deepcopy(self.evidence["local"]["B061"])
        v = self.evidence["state_scorer"]
        a = s["trials"]["cut:active_cnt_q[0]"]["slacks"]
        base = s["trials"]["base"]["slacks"]
        self.assertEqual(a[:2], base[:2])
        self.assertEqual(a[2:4], [None, None])
        a[2:4] = base[2:4]
        self.assertRaises(ValueError, eda_sdc.endpoint_summary, s, v)

    def test_stalled_read_still_matters(self):
        lines = eda_axi.reference([1, 3, 2, 2, 1])
        self.assertEqual(lines[:2], ["A 1 264 4 1", "A 3 768 4 1"])
        self.assertTrue(lines[2].startswith("R 0 3 "))
        self.assertTrue(lines[4].startswith("R 1 3 "))
        a, b = eda_axi.signature(lines)
        lines[2] += "1"
        c, d = eda_axi.signature(lines)
        self.assertEqual(a, c)
        self.assertNotEqual(b, d)

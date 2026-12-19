"""Offline negative controls for v18's engineering-only results."""

import unittest

from v11.core import read
from v18 import eda, eda_axi, eda_sdc, eda_tb


class Engineering(unittest.TestCase):
    def setUp(self):
        self.b = read(eda.RESULT)
        self.axi = self.b["B006"]
        self.tb = self.b["B060"]
        self.sdc = self.b["B061"]

    def test_scope(self):
        r = eda.verify()
        self.assertFalse(r["rankable"])
        self.assertEqual(r["official_end_to_end"], 0)
        self.assertEqual(r["B006"]["simulations"], 4864)
        self.assertEqual(r["B006"]["data_only"], 5)
        self.assertEqual(r["B006"]["unchanged_short"]["detected"], 10)
        self.assertEqual(r["B006"]["interleaved"]["detected"], 17)
        self.assertEqual(r["B060"]["bounded"], 5)
        self.assertIsNone(r["B060"]["formal_pass"])
        self.assertEqual(r["B061"]["four_digit_misses"], 8)
        self.assertEqual(r["B061"]["official_tasks"], 0)

    def test_capture_is_not_closure(self):
        self.b["official_end_to_end"] = 3
        with self.assertRaises(ValueError):
            eda.verify(self.b)

    def test_fault_mask_swap_preserves_counts(self):
        row = self.axi["cross_256"]["mask"]
        self.axi["cross_256"]["mask"] = [m[::-1] for m in row]
        with self.assertRaises(ValueError):
            eda_axi.verify(self.axi)

    def test_stall_trace_changed(self):
        self.axi["stall_corrupt"]["trace"] = self.axi["id31_stall"]["trace"]
        with self.assertRaises(ValueError):
            eda_axi.verify(self.axi)

    def test_idle_does_not_count_as_pass(self):
        self.tb["tb"]["usb_phy"] = self.tb["tb"]["pcm_slv"]
        with self.assertRaises(ValueError):
            eda_tb.verify(self.tb)

    def test_mc_adaptation_stays_separate(self):
        self.tb["tb"]["mc"] = self.tb["mc_local"]
        with self.assertRaises(ValueError):
            eda_tb.verify(self.tb)

    def test_bad_second_seed(self):
        self.tb["tb"]["spi"]["bounded"]["211"]["slots"] = 1
        with self.assertRaises(ValueError):
            eda_tb.verify(self.tb)

    def test_dual_drive_resolution(self):
        samples = self.tb["usb"]["samples"]
        self.assertEqual(samples[40][-1], "x")
        samples[40] = samples[40][:-1] + "0"
        with self.assertRaises(ValueError):
            eda_tb.verify(self.tb)

    def test_driver_isolation(self):
        self.tb["usb"]["isolated"]["rx_only"] = self.tb["usb"]["isolated"]["crg_only"]
        with self.assertRaises(ValueError):
            eda_tb.verify(self.tb)

    def test_clock_not_enable(self):
        samples = eda_tb.usb_expected()
        for n, pin in [(4, "clk_o"), (1, "fs_ce_o"), (True, "clk_o"), (None, "clk_o")]:
            self.assertFalse(eda_tb.usb_check(samples, n, "i_usb_crg/" + pin))

    def test_rounded_state_false_accept(self):
        self.sdc["fine:3"]["exact_score"] = self.sdc["fine:3"]["coarse_score"]
        with self.assertRaises(ValueError):
            eda_sdc.verify(self.sdc)

    def test_same_slack_different_source(self):
        self.assertEqual(self.sdc["omit:3"]["slack"], self.sdc["base"]["slack"])
        self.sdc["omit:3"]["exact"] = self.sdc["base"]["exact"]
        with self.assertRaises(ValueError):
            eda_sdc.verify(self.sdc)

    def test_wrong_pin(self):
        self.sdc["pair:7"]["slack"] = self.sdc["pair:5"]["slack"]
        with self.assertRaises(ValueError):
            eda_sdc.verify(self.sdc)

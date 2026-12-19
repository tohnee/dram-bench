"""Network-free regrade of the public issue-edge and bank FSM probes."""

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path("tools").resolve()))
from v12 import timing, timing_rtl


class Timing(unittest.TestCase):
    def setUp(self):
        self.native = json.loads(Path("results/v12/timing.json").read_text())
        self.rtl = json.loads(Path("results/v12/timing-rtl.json").read_text())

    def test_profiles_edges_and_directions(self):
        rows = self.native["rows"]
        summary = timing.summarize(rows)
        self.assertEqual(self.native["summary"], summary)
        self.assertEqual(len({r["profile"] for r in rows}), 13)
        self.assertEqual(len(rows), 225)
        self.assertEqual(summary["counts"]["probes"], 675)
        self.assertEqual(
            summary["scopes"][timing.VENDOR], {"histories": 40, "matched": 40}
        )
        self.assertEqual(
            summary["scopes"][timing.NATIVE], {"histories": 159, "matched": 159}
        )
        self.assertEqual(self.native["reference"]["sha256"], timing.VENDOR_SHA)
        self.assertEqual(len(self.native["excluded"]), 3)
        self.assertTrue(
            all("nCWL" in fields for fields in self.native["excluded"].values())
        )
        self.assertFalse(any("16000Mbps" in r["profile"] for r in rows))

    def test_manual_wtra_and_precharge(self):
        for speed, wait, rp in (("DDR5_4800B", 100, 39), ("DDR5_5600B", 115, 45)):
            cases = {name: e for name, _, _, _, e, _, _ in timing.ddr(speed, "off", 8)}
            self.assertEqual(cases["WR_RDA_same_bank"], 256 + wait)
            self.assertEqual(cases["RDA_REFab"], cases["RDA_ACT"] + 1)
            self.assertEqual(cases["RDA_ACT"], 256 + rp + (18 if rp == 39 else 21))
            self.assertEqual(cases["fifth_ACT"], 32)
            self.assertEqual(
                next(v[4] for v in timing.ddr(speed, "off", 16) if v[0] == "fifth_ACT"),
                40,
            )

    def test_half_cycle_offsets_and_stack_scope(self):
        for family, org, rcd, refresh in (
            ("HBM3", "HBM3_16Gb_8hi", 31, 560),
            ("HBM4", "HBM4_32Gb_16Hi", 39, 1060),
        ):
            es = {name: e for name, _, _, _, e, _, _ in timing.hbm(family, org)}
            self.assertEqual(es["ACT_RD"], 2 * rcd + 1)
            self.assertEqual(es["REFab_ACT"], 2 * refresh - 2)
            self.assertEqual(es["REFpb_ACT_SID"], es["REFpb_ACT_group"])
            self.assertLess(es["REFpb_ACT_SID"], es["REFpb_ACT_same"])
        self.assertFalse(
            any("SID" in v[0] for v in timing.hbm("HBM3", "HBM3_16Gb_4hi"))
        )

    def test_conflicts_preserved(self):
        rows = self.native["rows"]
        conditional = [r for r in rows if r["scope"] == timing.CONDITIONAL]
        shared = [r for r in rows if r["scope"] == timing.SHARED]
        self.assertEqual((len(conditional), len(shared)), (16, 10))
        for r in conditional:
            self.assertEqual(r["at_40ns"], "011")
            self.assertEqual(
                r["ready"],
                "000" if r["case"] in ("PREab_1_open", "PREab_8_open") else "011",
            )
        self.assertTrue(all(r["ready"] == "111" for r in shared))

    def test_unobservable_and_repeated_faults(self):
        rows = self.native["rows"]
        s = timing.summarize(rows)
        self.assertEqual((s["detected"], s["distinct_mutations"]), (207, 214))
        self.assertEqual(sum(len(r["mutations"]) for r in rows), 396)
        self.assertEqual(sum(f == "nFAW" and d == -1 for _, f, d in s["undetected"]), 2)
        self.assertEqual(
            sum(f == "nCCDS" and d == -1 for _, f, d in s["undetected"]), 5
        )
        early = [r for r in rows if r["case"] == "early_RDA_ACT"]
        self.assertEqual(len(early), 4)
        self.assertTrue(all(r["mutations"] == ["011", "011"] for r in early))
        self.assertFalse(any(f == "nRTP" for _, f, _ in s["undetected"]))

    def test_illegal_prefix_does_not_become_a_target_result(self):
        dev = SimpleNamespace(
            addr_vec=lambda **kw: kw, probe=lambda *_: SimpleNamespace(ready=False)
        )
        self.assertIsNone(
            timing.probe(dev, "DDR5", [("RD", timing.A, 0)], "ACT", timing.A, [1, 2, 3])
        )

    def test_missing_duplicate_and_bad_mutation(self):
        rows = self.native["rows"]
        for corrupt in (
            rows[:-1],
            rows + [rows[0]],
            [dict(rows[0], mutations=[]), *rows[1:]],
            [dict(rows[0], edge=0), *rows[1:]],
        ):
            with self.assertRaises(ValueError):
                timing.summarize(corrupt)

    def test_rtl_guard_regrade(self):
        rows = self.rtl["rows"]
        s = timing_rtl.summarize(rows)
        self.assertEqual(s, self.rtl["summary"])
        self.assertEqual(
            self.rtl["revision"], json.loads(timing_rtl.LOCK.read_text())["revision"]
        )
        self.assertEqual(
            [s[k]["native_ready"] for k in ("free", "guard_minus_one", "guard")],
            [1, 1, 6],
        )
        self.assertTrue(
            all(v["analytic_matches_native"] == v["n"] == 6 for v in s.values())
        )
        for corrupt in (
            rows[:-1],
            rows + [rows[0]],
            [dict(rows[0], edge=10), *rows[1:]],
        ):
            with self.assertRaises(ValueError):
                timing_rtl.summarize(corrupt)

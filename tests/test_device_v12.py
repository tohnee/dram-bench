"""No network, proprietary inputs, PDFs, or hardware required."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v12 import device as d


class DeviceEvidence(unittest.TestCase):
    def test_public_scope(self):
        report = d.read("results/v12/device.json")
        assets = d.read(d.LOCK)
        self.assertEqual(d.digest(d.LOCK), report["source_lock_sha256"])
        self.assertEqual(len({a["sha256"] for a in assets}), len(assets))
        self.assertFalse(report["rankable"])
        self.assertFalse(report["confirmed_die_failure_traces"])
        self.assertIsNone(report["hbm4"]["failures"])
        self.assertEqual(report["hbm4"]["verified_device_sources"], 0)
        self.assertEqual(report["enterprise"], "pending")

    def test_observed_ddr(self):
        r = d.read("results/v12/device.json")["ddr5"]
        self.assertEqual(r["modes"], 16)
        self.assertAlmostEqual(
            sum(q["billion_device_hours"] for q in r["summary"].values()), 75.4
        )
        for row in r["summary"].values():
            self.assertAlmostEqual(
                row["table1_od_ecc_no_fit"], row["table2_od_ecc_no_fit"]
            )
            self.assertAlmostEqual(
                sum(row["fit_by_type"].values()), row["fit_sum"], places=3
            )
        self.assertAlmostEqual(r["macro_mae_fit"]["pooled_share"], 0.05953186)
        self.assertLess(r["macro_mae_fit"]["pooled_share"], r["macro_mae_fit"]["zero"])
        # Supplier C reverses this other comparison. Keep each fold visible.
        c = r["held_vendor"]["C"]
        self.assertGreater(c["pooled_share"]["mae_fit"], c["all_permanent"]["mae_fit"])

    def test_sc_overlapping_hbm(self):
        r = d.read("results/v12/device.json")["sc25_field_aggregate"]["GH200_H100"]
        m = r["events_overlapping"]
        self.assertEqual(m["ue"], 24)
        self.assertEqual(m["ue"], m["dbe"] + m["consecutive_sbe"])
        self.assertEqual(m["ue"], m["rre"] + m["rrf"])
        self.assertAlmostEqual(r["mtbe_gpu_hours"], 146 * 608 * 24 / 24)

    def test_raw_logs(self):
        logs = d.read("results/v12/device.json")["hbm3_public_readback"]
        self.assertEqual(len(logs), 4)
        self.assertEqual(sum(r["detected"] for r in logs.values()), 60)
        for key, r in logs.items():
            self.assertEqual(r["injected"], 30 if "_inject" in key else 0)
            self.assertTrue(r["readback_pass"])
            self.assertEqual(r["unexpected_bad_words"], 0)
            self.assertEqual(r["ras_changes_and_flags"] is None, "mi300x" in key)

    def test_folds(self):
        cohort = {
            k: {
                "fit": [1.5, 2, 0 if i else 1],
                "permanent_proxy_fit": [i * 0.25, 2, i == 0 and 1 or 0],
                "summary": k,
            }
            for i, k in enumerate("ABC")
        }
        x, y = d.fold(["u", "v", "w"], cohort, "A")
        self.assertNotIn("summary", x)
        self.assertNotIn("permanent_proxy_fit", x)
        self.assertEqual(len(x["train"]), 2)
        self.assertNotIn(y, [q["permanent_proxy_fit"] for q in x["train"]])
        self.assertAlmostEqual(d.pooled(x)[2], 4.75 / 7)
        self.assertEqual(d.score(x, y, y)["mae_fit"], 0)
        self.assertEqual(d.score(x, y, [0] * 3)["underestimated_fit"], 3)
        self.assertIsNone(d.score(x, [0] * 3, [0] * 3)["relative_l1"])
        for bad in [
            [0] * 2,
            None,
            [0] * 4,
            [True, 0, 0],
            [1.6, 0, 0],
            [-1, 0, 0],
            [float("nan"), 0, 0],
            [float("inf"), 0, 0],
        ]:
            with self.assertRaises(ValueError):
                d.score(x, y, bad)

    def test_missed_controls_and_background_separate(self):
        m = {
            "counters_available": False,
            "bytes_tested": 400,
            "device_memory_bytes": 500,
            "coverage_fraction": 0.8,
            **{"bad_words_" + p: 0 for p in d.PATTERNS},
        }
        self.assertTrue(d.judge(m, 0)["readback_pass"])
        m["bad_words_hash"] = 1
        self.assertFalse(d.judge(m, 0)["readback_pass"])
        for key in ("bad_words_", "injected_", "injected_detected_"):
            m.update({key + p: 5 for p in d.PATTERNS})
        self.assertTrue(d.judge(m, 5)["readback_pass"])
        m["injected_detected_aaaa"] = 4
        m["bad_words_aaaa"] = 4
        m["bad_words_ones"] = 6
        result = d.judge(m, 5)
        self.assertFalse(result["readback_pass"])
        self.assertEqual(result["detected"], 29)
        self.assertEqual(result["unexpected_bad_words"], 1)
        for mutation in (
            {"bytes_tested": 399},
            {"coverage_fraction": 1},
            {"bad_words_aaaa": False},
            {"ecc_enabled": True},
            {"injected_detected_aaaa": 6},
        ):
            with self.assertRaises(ValueError):
                d.judge(m | mutation, 5)

    def test_cross_table_join(self):
        names = ["Mode-" + chr(65 + i) for i in range(16)]
        p4 = (
            "1.0 billion 2.0 billion 3.0 billion TABLE I. "
            + " ".join(m + " 1 2 3 No" for m in names)
            + " TABLE II. by OD-ECC 16 32 48"
        )
        p5 = (
            "TABLE III. "
            + " ".join(
                m + " " + ("0% 0% 100% " if m == names[0] else "100% 0% 0% ") * 3
                for m in reversed(names)
            )
            + " Figure 5."
        )
        _, c = d.parse_ddr(p4, p5)
        self.assertEqual(c["A"]["permanent_proxy_fit"], [1] + [0] * 15)
        for mutation in [
            p5.replace("100%", "90%", 1),
            p5.replace(names[1], names[0]),
            p5.replace(names[2], "Orphan"),
        ]:
            with self.assertRaises(ValueError):
                d.parse_ddr(p4, mutation)

    def test_cper_no_dimm(self):
        p = d.read("results/v12/device.json")["ddr5_platform"]
        self.assertFalse(p["dimm_attribution_supported"])
        self.assertEqual(p["primary_memory_validity"], 0)
        self.assertEqual(
            (p["raw_cper_records"], p["corrected_history_rows"], p["samples"]),
            (1, 14, 240),
        )
        self.assertEqual(p["total_error_counts"], [0, 1])
        self.assertEqual(p["bracketing_offsets_ms"], [-58, 508])
        self.assertEqual((p["memtest_passed"], p["memtest_total"]), (48, 48))

    def test_primary_memory_descriptor(self):
        import struct

        b = bytearray(280)
        b[:4] = b"CPER"
        b[6:10] = b"\xff" * 4
        struct.pack_into("<HIII", b, 10, 1, 2, 0, len(b))
        struct.pack_into("<II", b, 128, 200, 80)
        b[140] = 1
        b[144:160] = d.device_whea.MEMORY.bytes_le
        self.assertEqual(d.device_whea.memory_validity(b), 0)
        b[200] = 8
        self.assertEqual(d.device_whea.memory_validity(b), 8)
        for offset in (0, 10, 12, 128, 140, 144):
            modified = bytearray(b)
            modified[offset] ^= 1
            with self.assertRaises(ValueError):
                d.device_whea.memory_validity(modified)

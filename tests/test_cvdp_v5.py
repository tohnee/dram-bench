"""The public inventory and mutation evidence are not model accuracy metrics."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v5 import cvdp as c


class CorpusAudit(unittest.TestCase):
    def test_supply_chain(self):
        assets = list(c.assets())
        self.assertEqual(len({p for p, *_ in assets}), 687)
        self.assertEqual(sum(n for _, _, n, _ in assets), 1405802428)
        self.assertEqual(sum(p.suffix == ".bundle" for p, *_ in assets), 40)
        self.assertTrue(all(url.startswith("https://") for p, url, *_ in assets))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "fixture"
            path.write_bytes(b"abc")
            item = (path, "https://invalid.invalid", 3, c.sha(path))
            self.assertEqual(c.verify([item])["files"], 1)
            path.write_bytes(b"abd")
            with self.assertRaisesRegex(ValueError, "corrupt"):
                c.verify([item])
            with self.assertRaisesRegex(ValueError, "inspect locally"):
                c.fetch_one(item)

    def test_missing_and_duplicate_rows_do_not_pass(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "cases.jsonl"
            record = (
                json.dumps(
                    {
                        "id": "one",
                        "categories": ["development"],
                        "input": {"prompt": "demo"},
                    }
                )
                + "\n"
            )
            path.write_text(record)
            with self.assertRaisesRegex(ValueError, "count mismatch"):
                c.read_split(path, 2)
            path.write_text(record * 2)
            with self.assertRaisesRegex(ValueError, "duplicate ID"):
                c.read_split(path, 2)

    def test_exact_pairing_separates_test_and_prompt_changes(self):
        x = {"t": {"prompt": "task", "harness": {"fixture": 1}}}
        y = {"t": {"prompt": "task", "harness": {"fixture": 2}}}
        delta = c.changes(x, y)
        self.assertEqual((delta["changed_harness"], delta["changed_prompt"]), (1, 0))
        with self.assertRaisesRegex(ValueError, "unpaired"):
            c.changes(x, {"another": y["t"]})

    def test_xml_fails_closed(self):
        for entry in [
            "",
            "<testcase><skipped/></testcase>",
            "<testcase><error/></testcase>",
        ]:
            with self.assertRaises(ValueError):
                c.parse_xml(f"<testsuites>{entry}</testsuites>")
        for error, expected in [
            ("AssertionError", "rejected"),
            ("AttributeError", "error"),
        ]:
            xml = f'<testsuites><testcase><failure error_type="{error}"/></testcase></testsuites>'
            self.assertEqual(c.parse_xml(xml)["status"], expected)

    def test_report_denominators(self):
        report = json.loads((c.ROOT / "results/v5/cvdp.json").read_text())
        self.assertFalse(report["model_run"] or report["official_score"])
        self.assertEqual(report["lock"]["lock_sha256"], c.sha(c.LOCK))
        a = report["audit"]
        self.assertEqual(a["nvidia_unique_ids"], 872)
        self.assertEqual(a["heavy_context"]["matched_context_refs"], 100)
        m = a["mercor_candidate_only"]
        self.assertEqual((m["total"], m["code"], m["comprehension"]), (517, 394, 123))
        v = a["chipagents_verified"]
        self.assertEqual(
            (v["total"], v["cvdp"], v["shared_cvdp_ids_with_mercor_candidate"]),
            (653, 469, 394),
        )
        self.assertEqual(
            sum(v["comparison"][k]["changed_record"] for k in [c.NON, c.AGENT]), 351
        )
        t = a["upstream_card_totals"]
        self.assertEqual(
            t["weak_only"] + t["both"], t["added_checks"] + t["unstrengthened"]
        )
        self.assertEqual(t["unstrengthened"], 210)

    def test_recorded_counterexamples(self):
        s = json.loads((c.ROOT / "results/v5/cvdp.json").read_text())["simulation"]
        for key in ("nvidia", "chipagents", "local_command_guard"):
            suite = s["sdram"][key]
            self.assertEqual(suite["timed_control"]["status"], "passed")
            self.assertEqual(suite["cke_low"]["status"], "rejected")
            self.assertEqual(
                suite["bypass"]["status"],
                "rejected" if key == "local_command_guard" else "passed",
            )
            self.assertEqual(
                suite["internal_rename"]["status"],
                "error" if key == "nvidia" else "passed",
            )
        self.assertEqual(s["example"]["feedback_fault"]["status"], "rejected")
        self.assertEqual(s["example"]["seed_fault"]["status"], "passed")
        self.assertGreater(
            s["additional_verified_controls"]["chipbench_ram"]["read_zero"][
                "mismatches"
            ],
            0,
        )
        self.assertFalse(
            s["additional_verified_controls"]["rtllm_async_fifo"]["inverted_empty"][
                "passed"
            ]
        )


if __name__ == "__main__":
    unittest.main()

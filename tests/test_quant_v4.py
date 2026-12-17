"""Regression tests for the free response control panel."""

import json
import re
import sys
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v4 import quant


class FreeResponse(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "quant"
        self.answers = Path(tmp.name) / "response"
        self.rows = quant.cases()

    def test_recalculation(self):
        audit = quant.audit()
        self.assertEqual(audit["formula_matches"], 320)
        self.assertEqual(audit["families"], 45)
        self.assertEqual(audit["languages"], {"zh": 300, "en": 20})
        self.assertIsNone(audit["model_score"])
        # Analytic controls independent of old MCQ keys.
        for task, inputs, result in [
            ("S02.2", (20, 300, 100), 50),
            ("S02.3", (5, "0.5", 10, "8.854"), "2.2135"),
            ("S03.3", (1024, 1024, 8), 8),
            ("S04.2", (0, 10, 1, 8, 1), -2),
            ("S06.1", (30, 20), 10),
            ("S08.3", (1, 95), 950000),
            ("S10.2", (100, 10, 200), 20),
            ("S11.2", (2001, 1000), 3),
            ("S11.3", (0, 20, 35, 17), 37),
            ("S16.3", (10, 9), 3),
        ]:
            self.assertAlmostEqual(quant.RULES[task][1](*map(D, inputs)), D(result))
        self.assertIn("漏极电流", self.rows["S10-002"]["prompt"])

    def test_random_opaque_packets(self):
        folder = self.dest.parent / "other"
        self.assertNotEqual(quant.export(self.dest), quant.export(folder))
        first = (self.dest / "public" / "zh.jsonl").read_text().splitlines()
        second = (folder / "public" / "zh.jsonl").read_text().splitlines()
        self.assertNotEqual(
            [json.loads(t)["prompt"] for t in first],
            [json.loads(t)["prompt"] for t in second],
        )
        p = set()
        for name, n in [("zh", 300), ("en", 20)]:
            lines = (self.dest / "public" / (name + ".jsonl")).read_text().splitlines()
            self.assertEqual(n, len(lines))
            for line in lines:
                t = json.loads(line)
                self.assertEqual(set(t), {"id", "prompt"})
                self.assertRegex(t["id"], r"^[0-9a-f]{32}$")
                self.assertIsNone(
                    re.search(r"S[0-9]{2}[-.]| [ABCD]\)|closest option", t["prompt"])
                )
                p.add(t["id"])
        self.assertEqual(len(p), 320)
        with self.assertRaises(FileExistsError):
            quant.export(self.dest)

    def test_value_boundaries(self):
        row = {"value": D(-1000), "unit": "mV"}
        for v, state in [
            (-1000, "pass"),
            (-999.995, "pass"),
            (-1000.00501, "numeric"),
            (1000, "numeric"),
            (True, "format"),
            ("-1000", "format"),
            (D("NaN"), "format"),
            (D("Infinity"), "format"),
        ]:
            self.assertEqual(quant.check(row, {"value": v, "unit": "mV"}), state)
        self.assertEqual(quant.check(row, {"value": -1, "unit": "V"}), "unit")
        self.assertEqual(
            quant.check(
                {"value": D(20), "unit": "cycle"}, {"value": 20.00001, "unit": "cycle"}
            ),
            "numeric",
        )

    def test_reference_and_empty(self):
        quant.export(self.dest)
        mapping, _ = quant.dispatch(self.rows, (self.dest / "private.key").read_bytes())
        self.answers.write_text("")
        report = quant.grade(self.dest, self.answers)
        self.assertEqual(report["states"], {"missing": 320})
        self.assertEqual(report["main"]["passed"], 0)
        self.assertEqual(report["main"]["n"], 300)
        self.assertEqual(report["en_translation"]["paired"], {"neither": 20})
        data = []
        for uid, key in mapping.items():
            x = self.rows[key]
            data.append(
                json.dumps(
                    {"id": uid, "value": float(f"{x['value']:.6g}"), "unit": x["unit"]}
                )
            )
        self.answers.write_text("\n".join(data))
        report = quant.grade(self.dest, self.answers)
        self.assertEqual(report["main"]["passed"], 300)
        self.assertEqual(report["main"]["stem_status"]["original_stem"]["n"], 207)
        self.assertEqual(report["main"]["stem_status"]["clarified_stem"]["n"], 93)
        self.assertEqual(report["en_translation"]["paired"], {"both": 20})
        self.assertEqual(len(report["items"]), 320)
        self.assertFalse(report["eligible_for_benchmark_gold"])

    def test_bad_envelope(self):
        quant.export(self.dest)
        file = self.dest / "public" / "zh.jsonl"
        uid = json.loads(file.read_text().splitlines()[0])["id"]
        line = json.dumps({"id": uid})
        for invalid in [
            line + "\n" + line,
            '{"id":"a"}',
            '{"id":"a","id":"' + uid + '"}',
            "{}",
        ]:
            self.answers.write_text(invalid)
            with self.assertRaises(ValueError):
                quant.grade(self.dest, self.answers)
        self.answers.write_text(line)
        self.assertEqual(
            quant.grade(self.dest, self.answers)["states"],
            {"format": 1, "missing": 319},
        )
        file.write_text("tampered")
        with self.assertRaises(ValueError):
            quant.grade(self.dest, self.answers)


if __name__ == "__main__":
    unittest.main()

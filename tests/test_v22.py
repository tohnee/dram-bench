"""Public regressions for the four layers. All external scores here are fictitious."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v19 import entry
from v22 import assessment, gdpx, report


class ExternalReference(unittest.TestCase):
    def setUp(self):
        self.example = Path("data/v22/example.json").read_bytes()
        self.data = json.loads(self.example)

    def score(self, obj):
        return gdpx.reconcile(json.dumps(obj).encode())

    def test_mean_uses_partners_and_keeps_provenance(self):
        result = gdpx.reconcile(self.example)
        self.assertEqual(result["partner_mean_percent"], "50.0")
        self.assertNotEqual(result["partner_mean_percent"], "51.2")
        self.assertEqual(result["origin"], "synthetic_example")
        self.assertEqual(result["attribution"], "GDPx by SemiAnalysis")
        self.assertIsNone(result["local_score"])
        self.assertFalse(result["rankable"])
        self.assertEqual(result["model"], self.data["model"])
        self.assertEqual(result["local_runs"], 0)
        self.data["results"].reverse()
        self.assertEqual(self.score(self.data)["partner_mean_percent"], "50.0")

    def test_reported_values_preserve_raw_precision_and_are_never_verified_runs(self):
        self.data["origin"] = "external_reference"
        for r in self.data["results"]:
            r["score"] = 41.05
        out = self.score(self.data)
        self.assertEqual(out["partner_mean_percent"], "41.1")
        self.assertFalse(out["source_authenticated"])
        self.assertNotIn("official_score", out)
        self.assertNotEqual(
            out["input_sha256"], gdpx.reconcile(self.example)["input_sha256"]
        )

    def test_incomplete_mixed_and_ambiguous_records_fail(self):
        for key, bad in [
            ("version", "2.0"),
            ("domain", "hardware-design"),
            ("unit", "fraction"),
            ("metric", "partialScore"),
            ("origin", "local_run"),
            ("updatedAt", "2026-02-29"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.score({**self.data, key: bad})
        for key, bad in [
            ("modelId", "different"),
            ("partnerId", "ergodex"),
            ("partnerId", "unknown"),
            ("tasks", 0),
            ("tasksScored", 9),
            ("tasksScored", 10.0),
            ("score", None),
            ("score", False),
            ("score", 100.01),
            ("score", -1),
            ("score", "52"),
            ("score", float("nan")),
            ("score", float("inf")),
        ]:
            obj = copy.deepcopy(self.data)
            obj["results"][0][key] = bad
            with self.subTest(key=key, value=bad), self.assertRaises(ValueError):
                self.score(obj)
        for rows in [self.data["results"][:2], self.data["results"] * 2]:
            with self.assertRaises(ValueError):
                self.score({**self.data, "results": rows})
        with self.assertRaises(ValueError):
            gdpx.reconcile(b'{"unit":"percent","unit":"percent",' + self.example[1:])
        with self.assertRaises(ValueError):
            self.score({**self.data, "model": {"id": "missing_config"}})

    def test_external_never_routes_to_local_grader(self):
        with self.assertRaises(ValueError):
            assessment.packet("B001", "A")
        with self.assertRaises(ValueError):
            assessment.packet("L4", "A")
        p = assessment.packet("L1", "A")
        with self.assertRaises(ValueError):
            assessment.evaluate("L1", self.data, p["pin"], p["pin"])


class FourLayers(unittest.TestCase):
    def test_exact_partition_and_pair_separation(self):
        seen = set()
        for layer, count in [("L1", 57), ("L2", 72), ("L3", 20)]:
            forms = [assessment.packet(layer, side) for side in "AB"]
            ids = [{c["id"] for c in f["cases"]} for f in forms]
            self.assertFalse(ids[0] & ids[1])
            self.assertEqual(list(map(len, ids)), [count, count])
            self.assertFalse(seen & (ids[0] | ids[1]))
            seen.update(*ids)
            for f in forms:
                self.assertEqual(f["origin"], "dram_bench_local")
                self.assertTrue(all(set(c) == {"id", "input"} for c in f["cases"]))
                self.assertNotIn("GDPx", json.dumps(f))
            for a, b in assessment.groups(layer):
                self.assertEqual((a["id"] in ids[0]) + (b["id"] in ids[0]), 1)
            self.assertTrue(
                "Important dv qualification" in forms[0]["instructions"]
                if layer == "L1"
                else "Important dv qualification" not in forms[0]["instructions"]
            )
        self.assertEqual(seen, {r["id"] for r in entry.material("challenge")})

    def test_pair_needs_both_complete_witnesses(self):
        for layer in ("L1", "L2", "L3"):
            pins = [assessment.packet(layer, side)["pin"] for side in "AB"]
            groups = assessment.groups(layer)
            answers = {r["id"]: r["y"] for pair in groups for r in pair}
            got = assessment.evaluate(layer, answers, *pins)
            self.assertEqual(
                sum(m["complete"] for m in got["metrics"].values()), len(groups)
            )
            self.assertFalse(got["rankable"])
            self.assertNotIn("gdpx_score", got)
            item = groups[0][0]
            answers[item["id"]] = item["y"][:1]
            got = assessment.evaluate(layer, answers, *pins)
            self.assertEqual(
                sum(m["complete"] for m in got["metrics"].values()), len(groups) - 1
            )
            with self.assertRaises(ValueError):
                assessment.evaluate(layer, answers, *reversed(pins))
            with self.assertRaises(ValueError):
                assessment.evaluate(layer, {"foreign": [True]}, *pins)

    def test_grade_uses_actual_forms_and_isolated_answers(self):
        with tempfile.TemporaryDirectory() as root:
            submissions = []
            for side in "AB":
                form, answer = Path(root) / side, Path(root) / (side + ".answer")
                paper = assessment.packet("L2", side)
                form.write_text(json.dumps(paper))
                answer.write_text("{}")
                submissions.append((form, answer))
            out = assessment.grade_forms("L2", submissions)
            self.assertEqual(sum(r["invalid"] for r in out["metrics"].values()), 144)
            submissions[0][1].write_text(json.dumps({paper["cases"][0]["id"]: [True]}))
            with self.assertRaises(ValueError):
                assessment.grade_forms("L2", submissions)
            submissions[0][1].write_text("{}")
            paper["cases"].pop()
            submissions[1][0].write_text(json.dumps(paper))
            with self.assertRaises(ValueError):
                assessment.grade_forms("L2", submissions)

    def test_catalog_and_no_score_promotion(self):
        summary = report.build()
        self.assertIsNone(summary["aggregate_score"])
        self.assertFalse(summary["rankable"])
        self.assertFalse(summary["production_allowed"])
        layers = summary["layers"]
        self.assertEqual(list(layers), ["L1", "L2", "L3", "L4"])
        ref = layers["L1"]["gdpx"]
        self.assertEqual(
            (ref["listed_tasks"], ref["public_examples"], ref["local_runs"]), (34, 3, 0)
        )
        self.assertIsNone(ref["local_score"])
        self.assertFalse(ref["native_available"])
        self.assertEqual(layers["L1"]["public_controls"]["primary_records"], 1264)
        self.assertEqual(layers["L4"]["field"]["enterprise"], "pending")
        self.assertEqual(set(layers["L4"]["field"]["denominators"].values()), {None})
        self.assertIsNone(layers["L4"]["field"]["scores"])
        kinds = {}
        for k in ("L1", "L2", "L3"):
            kinds.update(layers[k]["historical_primary"])
        self.assertEqual(sum(x["planned"] for x in kinds.values()), 149)
        self.assertEqual(sum(x["evaluable"] for x in kinds.values()), 148)
        self.assertEqual(sum(x["complete"]["astra"] for x in kinds.values()), 139)
        self.assertEqual(sum(x["complete"]["deepseek"] for x in kinds.values()), 110)
        self.assertEqual(sum(x["complete"]["kimi"] for x in kinds.values()), 59)

    def test_manifest_is_portable_across_checkouts(self):
        expected = json.loads(Path("results/v22/manifest.json").read_text())
        self.assertIn("results/v21/manifest.json", expected)
        for name in expected:
            self.assertFalse(Path(name).is_absolute() or ".." in Path(name).parts)
        self.assertEqual(expected, report.manifest())

    def test_report_and_handbook_preserve_both_denominators(self):
        summary = json.loads(Path("results/v22/summary.json").read_text())
        book = Path("docs/handbook.zh.md").read_text().split('<a id="s129"></a>')[1]
        report_text = Path("docs/review-v22.zh.md").read_text()
        book_rows = [line for line in book.splitlines() if line.startswith("| L")]
        report_rows = [
            line
            for line in report_text.splitlines()
            if line.startswith("| L") and "　" in line
        ]
        for line, detail, kind in zip(
            book_rows,
            report_rows,
            (
                "dv",
                "eco",
                "state",
                "circuit",
                "ddr",
                "chain",
                "bank",
                "repair",
                "screen",
            ),
            strict=True,
        ):
            layer = line[2:4]
            row = summary["layers"][layer]["historical_primary"][kind]
            common = [str(row["complete"][m]) for m in ("astra", "deepseek", "kimi")]
            expected = common + [str(row["valid_all"])]
            self.assertEqual(
                [x.strip() for x in line.split("|")[2:-1]],
                [f"{row['evaluable']} / {row['planned']}"] + expected,
            )
            self.assertEqual(
                [x.strip() for x in detail.split("|")[2:-1]],
                [str(row["planned"]), str(row["evaluable"])] + expected,
            )
            self.assertTrue(detail.startswith("| " + layer))
        dv = summary["layers"]["L1"]["historical_primary"]["dv"]
        self.assertEqual(dv["valid_all"], 0)
        self.assertTrue(all(n is None for n in dv["complete_on_valid_all"].values()))

    def test_handbook_current_overlay_keeps_history(self):
        import handbook

        rows = handbook.inventory()
        self.assertEqual(len(rows), 191)
        b = next(r for r in rows if r["id"] == "B001")
        self.assertEqual((b["mode"], b["mode15"]), ("未见接入", "待接入"))
        self.assertEqual((b["layer22"], b["mode22"]), ("L1", "外部参照"))
        self.assertTrue(Path(b["evidence22"]).is_file())
        self.assertEqual(
            {r["layer22"] for r in rows if r.get("layer22")}, {"L1", "L2", "L3", "L4"}
        )

    def test_cli_refuses_to_export_enterprise_cases(self):
        cmd = [sys.executable, "-m", "v22", "export", "L4", "A"]
        failed = subprocess.run(cmd, check=False, capture_output=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(failed.stdout, b"")

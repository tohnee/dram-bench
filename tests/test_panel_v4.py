"""Tests for the blind assignment, real-data holdout and cross-checked references."""

import sys, tempfile, unittest, math
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dramcheck as cli
from v4 import transfer, charge, latency, panel


class Panel(unittest.TestCase):
    def test_packets(self):
        lock, packets = panel.freeze(panel.SEED, "77" * 32)
        self.assertEqual(
            [len(batch) for batch in packets.values()], [16, 16, 16, 16, 38, 38]
        )
        self.assertEqual(len(lock["keys"]), 140)
        self.assertFalse(
            set(lock["keys"])
            & set(panel.read("results/v4/answers/private.json")["keys"])
        )
        sides = {}
        items, _ = panel.collect(panel.SEED)
        for batch, rows in packets.items():
            for x in rows:
                self.assertEqual(set(x), {"id", "prompt"})
                cluster = items[lock["keys"][x["id"]]][2]["cluster"]
                sides.setdefault(cluster, set()).add(batch[-1])
        self.assertTrue(all(s == set("AB") for s in sides.values()))

    def test_grade_rejects_mismatch_and_counts_missing(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "new"
            lock = panel.export(p)["manifest_sha256"]
            for folder in p.iterdir():
                if folder.is_dir():
                    panel.save(folder / "answers.json", {})
            r = panel.grade(p, "empty", lock)
            self.assertEqual(sum(x["missing"] for x in r["summary"]), 140)
            with self.assertRaises(ValueError):
                panel.evalforge(p / "test.db", [r])
            with self.assertRaises(ValueError):
                panel.grade(p, "empty", "0" * 64)
            f = p / "deviceA" / "answers.json"
            f.write_text('{"other":null}')
            with self.assertRaises(ValueError):
                panel.grade(p, "wrong", lock)
            f.write_text("{}")
            (p / "deviceA" / "tasks.json").write_text("[]")
            with self.assertRaises(ValueError):
                panel.grade(p, "tampered", lock)

    def test_types(self):
        for raw in ('{"a":1,"a":2}', "[NaN]", "1e999", "Infinity"):
            with self.assertRaises(ValueError):
                panel.strict(raw)

    def test_control_pairs(self):
        report = panel.controls()
        self.assertEqual(report["pairs"], 70)
        for family in report["families"].values():
            self.assertEqual(family["partner_answer_accepted"], 0)
            self.assertEqual(family["mutant_rejected"], family["tasks"])

    def test_regrade(self):
        self.assertEqual(cli.published(), panel.read("results/v4/max.json"))
        self.assertEqual(
            cli.quantitative_replay(), panel.read("results/v4/numeric.json")
        )

    def test_rc_special_case(self):
        # Equal capacitors, R=20k, tau=200ps. At one time constant BL moves 1-exp(-1) of half the gap.
        x = charge.curves([[20, 20, 20000, 0, 1000, 500]])
        self.assertAlmostEqual(x[0][0], 250 * (1 - math.exp(-1)))
        self.assertEqual(x[0], x[1])
        c = charge.cases(0)[0]
        self.assertFalse(
            charge.grade(c, dict(charge.reference(c), final_margin_mV=True))["passed"]
        )

    def test_latency(self):
        rows = latency.cases(panel.SEED)
        self.assertEqual(len(rows), 60)
        full = [latency.reference(x) for x in rows[::2]]
        self.assertEqual(sum(x["RCD"]["fastest_ps"] == 10000 for x in full), 26)
        self.assertEqual(sum(x["RP"]["fastest_ps"] == 10000 for x in full), 29)
        # Perturbing coverage must never justify a faster selection.
        for a, b in zip(rows[::2], rows[1::2]):
            for axis in latency.PAT:
                x, y = (latency.reference(z)[axis]["fastest_ps"] for z in (a, b))
                self.assertGreaterEqual(y or 99999, x or 99999)

    def test_vendor_disjoint(self):
        for vendor, p, t in transfer.folds():
            self.assertEqual(len(p["train"]) + len(t), 30)
            self.assertEqual({x["id"] for x in p["query"]}, set(t))
            self.assertTrue(all(set(q) == {"id", "x"} for q in p["query"]))
            withheld = {
                tuple(row["z"])
                for row in panel.read(transfer.DATA)["rows"]
                if row["vendor"] == vendor
            }
            self.assertEqual(withheld, {(*q["x"], t[q["id"]]) for q in p["query"]})
            self.assertTrue(
                withheld.isdisjoint({(*r["x"], r["y"]) for r in p["train"]})
            )

    def test_weight_reversal(self):
        r = transfer.evaluate("results/v4/forecast", True)
        self.assertEqual(panel.read("results/v4/transfer.json"), r)
        self.assertGreater(r["macro"]["mae_subject"], r["macro"]["mae_copy_cc"])
        self.assertLess(
            r["module_weighted"]["mae_subject"], r["module_weighted"]["mae_copy_cc"]
        )

    def test_bad_interval(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "A.json"
            a = panel.read("results/v4/forecast/A.json")
            a[next(iter(a))] = [1, 2, 3]
            panel.save(f, a)
            with self.assertRaises(ValueError):
                transfer.evaluate(d, True)

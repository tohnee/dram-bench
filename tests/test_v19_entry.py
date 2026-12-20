"""Public export, historical repository access and readiness boundaries."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
import handbook
import repairs


class Archive(unittest.TestCase):
    def test_parent_alias_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            physical = root / "physical"
            physical.mkdir()
            alias = root / "tmp"
            alias.symlink_to(physical, target_is_directory=True)
            src = physical / "src"
            src.mkdir()
            (src / "f").write_text("ok")
            (src / "x").symlink_to(src / "f")
            (physical / "out").write_text("no")
            with (
                patch("tempfile.TemporaryDirectory") as scratch,
                patch.object(
                    repairs,
                    "unpack",
                    side_effect=lambda case, vault, d: Path(d) / "src",
                ),
                patch.object(repairs, "prompt", side_effect=lambda c, txt: txt),
            ):
                scratch.return_value.__enter__.return_value = str(alias)
                self.assertEqual(repairs.test({"source": "f"}, None, "prompt"), "ok")
                for path in ["x", "../out", str(physical / "out")]:
                    with self.assertRaises(ValueError):
                        repairs.test({"source": path}, None, "prompt")


class Public(unittest.TestCase):
    def test_catalog(self):
        rows = handbook.inventory()
        self.assertEqual(len(rows), 191)
        self.assertTrue(all(row.get("use19") and row.get("ready19") for row in rows))
        self.assertEqual(sum(r["use19"].startswith("E") for r in rows), 12)
        self.assertTrue(
            all(
                r["ready19"] == "原分隔离"
                for r in rows
                if r["id"] in ["X16", "B058", "X59", "X57", "X61"]
            )
        )

    def test_export_grade(self):
        from v19 import entry

        for lane, n in [("foundation", 320), ("theory", 60), ("engineering", 218)]:
            pub = entry.packet(lane)
            self.assertEqual(len(pub["cases"]), n)
            self.assertEqual(set(pub["cases"][0]), {"id", "input"})
            self.assertFalse(entry.evaluate(lane, {}, pub["pin"])["rankable"])
            with self.assertRaises(ValueError):
                entry.evaluate(lane, {}, "a" * 64)
            with self.assertRaises(ValueError):
                entry.evaluate(lane, {"fake": []}, pub["pin"])

    def test_control(self):
        from v19 import entry

        r = entry.control()
        self.assertEqual(r["foundation"]["zh_pass"], 300)
        self.assertEqual(r["foundation"]["macro"], 1)
        self.assertEqual(len(r["foundation"]["families"]), 45)
        self.assertTrue(
            all(v["complete"] == v["pairs"] for v in r["challenge"]["metrics"].values())
        )

    def test_transport(self):
        from v19 import entry

        for text in [b'{"x":[1],"x":[1]}', b'{"x":[NaN]}', b"[]", b'{"x":Infinity}']:
            with self.assertRaises(ValueError):
                entry.parse(text)

    def test_mutation_controls(self):
        from v19 import audit

        rows = audit.calibrate()
        self.assertEqual(set(rows["dev"]), set(rows["challenge"]))
        self.assertGreaterEqual(len(rows["challenge"]), 9)
        for k, r in rows["challenge"].items():
            self.assertGreater(r["broken_pairs"], 0, k)
        self.assertGreater(
            rows["challenge"]["dv"]["broken_pairs"], rows["dev"]["dv"]["broken_pairs"]
        )

    def test_legacy_attacks(self):
        from v19 import audit

        self.assertEqual(
            audit.legacy(),
            {"ddr": 24, "chain": 54, "bank": 48, "state": 32, "circuit": 12},
        )

    def test_program_control(self):
        from v19 import audit

        self.assertTrue(audit.PROGRAM.is_file())

    def test_preflight_rejects_weak_packets(self):
        from v19 import audit, entry

        self.assertEqual(audit.gaps(entry.material("challenge")), [])
        self.assertIn("eco", audit.gaps(entry.material("dev")))
        self.assertEqual(
            audit.gaps(entry.material("challenge", supplement=False)), ["eco"]
        )

    def test_private_gate(self):
        from v19 import audit

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            pin = audit.freeze(root)
            self.assertEqual(len(pin["plan"]), 64)
            self.assertEqual((root / "holdout.json").stat().st_mode & 0o077, 0)
            self.assertNotIn("seed", pin)
            with self.assertRaises(ValueError):
                audit.freeze(root)

    def test_offline_receipts_cannot_promote(self):
        import copy

        from v11.core import read
        from v19 import evidence

        f = read("results/v19/local.json")
        self.assertEqual(evidence.local(f)["decisions"], 720)
        for modify in ("denominator", "vendor", "missing", "correct", "weight"):
            bad = copy.deepcopy(f)
            first = next(iter(bad["rounds"][0].values()))["metrics"]["ddr"]
            if modify == "vendor":
                bad["frontier"]["Google"] = 0
            if modify == "denominator":
                first["n"] += 1
            if modify == "missing":
                bad["rounds"].pop()
            if modify == "correct":
                first["correct"] += 1
            if modify == "weight":
                bad["plan"]["weights"].popitem()
            with self.assertRaises(ValueError):
                evidence.local(bad)

    def test_no_ceiling_points_or_posthoc_winner(self):
        from v19.compare import classify

        self.assertEqual(classify([[2, 2], [2, 2], [2, 2]], 2)["use"], "admission")
        self.assertEqual(classify([[0, 0]] * 3, 2)["use"], "floor")
        self.assertEqual(classify([[0, None], [0, 1], [0, 1]], 2)["use"], "incomplete")
        self.assertEqual(classify([[0, 1], [1, 0], [1, 1]], 2)["use"], "unstable")
        strong = classify([[0, 2]] * 3, 2)
        self.assertEqual(strong["use"], "consistent_gap")
        self.assertFalse(strong["rankable"])
        with self.assertRaises(ValueError):
            classify([[0, True]] * 3, 2)
        with self.assertRaises(ValueError):
            classify([[3, 1]] * 3, 2)
        with self.assertRaises(ValueError):
            classify([[0, 1]] * 2, 2)

    def test_wave_pairing(self):
        from v11.core import read
        from v19 import compare

        base = read("results/v19/reference.json")
        matrix = [
            [dict(base, plan_pin=str(i) * 64, votes=base["answer_sha256"])] * 2
            for i in range(3)
        ]
        self.assertTrue(
            all(
                d["use"] == "admission"
                for d in compare.compare(matrix)["tasks"].values()
            )
        )
        with self.assertRaises(ValueError):
            compare.compare([matrix[0]] * 3)
        with self.assertRaises(ValueError):
            compare.compare([[matrix[0][0], matrix[2][1]], *matrix[1:]])

    def test_separate_reserves(self):
        from v19 import reserve

        self.assertEqual(len(reserve.inputs([{"x": {"a": 1}}, {"x": {"a": 1}}])), 1)
        with self.assertRaises(ValueError):
            reserve.validate({"plans": []})

    def test_public_instructions_unambiguous(self):
        from v19 import entry

        f = entry.packet("foundation")
        self.assertTrue(all('"id":' not in c["input"] for c in f["cases"]))
        t, e = [entry.packet(k)["instructions"] for k in ["theory", "engineering"]]
        self.assertNotIn("Output only source", e)
        self.assertNotIn("Output only source", t)
        self.assertNotIn("repair. Array", e)
        self.assertNotIn("ddr. x.prefix", t)
        self.assertIn("x.lies", e)
        self.assertIn("repair. Array", t)

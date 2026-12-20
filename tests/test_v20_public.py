import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v20 import audit, boundary, compare, native, panel, receipt, runner
from v20 import source as s
from v20.__main__ import main


class LockedSources(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(len(audit.index()), 1264)
        self.assertEqual(
            audit.overlap(audit.index()),
            {
                "common_ids": 394,
                "different_record": 351,
                "different_harness": 305,
                "different_input_hash": 149,
            },
        )
        self.assertEqual(main(["layers"])["aggregate_score"], None)
        self.assertEqual(main(["layers"])["field"]["production_allowed"], False)
        self.assertIsNone(main(["layers"])["public"]["drambench"]["model_tasks"])
        self.assertEqual(main(["field"])["enterprise"], "pending")

    def test_no_reference(self):
        for kind in ("heavy", "code"):
            card = (
                kind,
                "x",
                {
                    "context": {"a": "public"},
                    "prompt": "q",
                    "system_message": "role",
                    "patch": {"very_secret.sv": "key"},
                    "harness": {"t": "private"},
                },
            )
            self.assertEqual(
                s.public(card),
                {"prompt": "q", "context": {"a": "public"}, "system_message": "role"},
            )
            self.assertEqual(s.targets(card), ["very_secret.sv"])
        self.assertNotIn("very_secret", panel.question(card))
        self.assertEqual(panel.answer(card, '{"a":"x"}'), {"a": "x"})

    def test_output_contract(self):
        card = (
            "code",
            "x",
            {"input": {"prompt": "q"}, "output": {"context": {"file": "secret"}}},
        )
        self.assertNotIn("secret", panel.question(card))
        self.assertEqual(panel.answer(card, "foo"), {"file": "foo"})
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "out"
            s.export(card, p)
            self.assertEqual(s.load(p / "prompt.json")["paths"], ["file"])
            with self.assertRaises(ValueError):
                s.export(card, p)

    def test_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            (root / "link").symlink_to(root)
            for name in ("../x", "link/x", "/x", "a/./b", ".git/t", "a//b", "a\\test"):
                with self.assertRaises(ValueError):
                    native.apply_files(root, [name], {name: "x"})
            with self.assertRaises(ValueError):
                native.apply_files(root, ["a"], {"b": "x"})
            native.apply_files(root, ["b"], {"b": "yes"})
            self.assertEqual((root / "b").read_text(), "yes")

    def test_ambiguous_logs(self):
        for text in (
            "success",
            "Mismatches: 0 in 0 samples",
            "Mismatches: 0 in 1 samples\nMismatches: 1 in 1 samples",
        ):
            with self.assertRaises(native.Blocked):
                native.tb_result("chipbench", text)
        self.assertFalse(native.tb_result("chipbench", "Mismatches: 1 in 50 samples"))
        for text in ("", "== Your Design Passed ==\n== failed =="):
            with self.assertRaises(native.Blocked):
                native.tb_result("rtllm", text)

    def test_source_policy(self):
        for op in (
            "$finish;",
            '$display("pass");',
            '$system("x");',
            "force tb.pass=1;",
            '\x60include "test.sv"',
        ):
            with self.assertRaises(native.Blocked):
                native.sv_source(op)

    def test_original_seed_metadata(self):
        seeds = [101, 202]
        row = {"seed_results": [{"detail": "Passed (seed=101)"}, {"stage": "sta"}]}
        self.assertEqual(native.seed_ids(row, seeds), [101, None])
        for wrong in (
            {"seed": 101},
            {"detail": "seed = 101"},
            {"seed": True},
            {"reason": "seed: 303"},
        ):
            row["seed_results"][1] = wrong
            with self.assertRaises(ValueError):
                native.seed_ids(row, seeds)
        with self.assertRaises(ValueError):
            native.seed_ids({"seed_results": [{}, {}, {}]}, seeds)

    def test_pair_invariants(self):
        idx = audit.index()
        rows = [
            {"task_id": k[8:], "reward": 0, "verdict": "FAIL"}
            for k in idx
            if k.startswith("silicon/")
        ]
        a = {"mode": "oracle", "results": rows, "total_tasks": 94, "passed_tasks": 0}
        b = a | {"mode": "starter"}
        self.assertEqual(
            {r["status"] for r in runner.check_silicon(a, b, idx).values()}, {"review"}
        )
        with self.assertRaises(ValueError):
            runner.check_silicon(a | {"results": [rows[0]] * 94}, b, idx)
        with self.assertRaises(ValueError):
            runner.check_silicon(
                a
                | {
                    "passed_tasks": 1,
                    "results": [rows[0] | {"verdict": "PASS", "reward": 1}] + rows[1:],
                },
                b,
                idx,
            )

    def test_strict_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f"
            for data in ('{"a":1,"a":2}', '{"a":NaN}'):
                p.write_text(data)
                with self.assertRaises(ValueError):
                    s.load(p)

    def test_local_only(self):
        q, y = runner.timing()
        self.assertNotIn("observed", json.dumps(q))
        self.assertEqual((len(y), sum(map(len, y.values()))), (100, 330))
        self.assertEqual(boundary.shortcut()["matched"], 100)
        self.assertIsNone(boundary.shortcut()["jedec_coverage"])
        self.assertEqual(runner.trace_grade(y, q["pin"])["false_allow"], 0)
        k = next(iter(y))
        for invalid in ({}, y | {k: [0] * len(y[k])}, y | {"extra": []}):
            with self.assertRaises(ValueError):
                runner.trace_grade(invalid, q["pin"])
        with self.assertRaises(ValueError):
            runner.trace_grade(y, "incorrect")

    def test_new_boundaries(self):
        obs = {
            "pin": "frozen",
            "labels": {"a": -1, "b": 16, "c": 32, "d": 40},
            "after": dict.fromkeys("abcd", 7),
            "devices": dict.fromkeys("abcd", "ddr3"),
        }
        z = boundary.grade({"a": 8, "b": 15, "c": 33, "d": -1}, "frozen", obs)
        self.assertEqual(
            z["counts"],
            {"spurious_window": 1, "early": 1, "late": 1, "missed_window": 1},
        )
        for t in (True, 0, 7, 1032, 8.0):
            with self.assertRaises(ValueError):
                boundary.grade(obs["labels"] | {"a": t}, "frozen", obs)
        with self.assertRaises(ValueError):
            boundary.grade(obs["labels"], "unbound", obs)

    def test_graded_text(self):
        x = {
            "category": 6,
            "metric": "BLEU-2",
            "mode": "lexical",
            "value": 0.4,
            "rouge2": 0.9,
            "dual_pass": False,
        }
        audit.lex(x, {"category": "cid006"})
        for y in (x | {"dual_pass": True}, x | {"value": True}, x | {"rouge2": 1.1}):
            with self.assertRaises(ValueError):
                audit.lex(y, {"category": "cid006"})


class Comparison(unittest.TestCase):
    def setUp(self):
        self.plan = s.seal(panel.protocol())
        self.item = {
            "model": s.MODELS[0],
            "id": "case",
            "submitted": True,
            "protocol": self.plan,
            "input": "ctx",
            "prompt": "p",
            "seconds": 200,
            "tokens": 64000,
            "status": "verdict",
            "passed": True,
        }

    def test_no_missing_as_loss(self):
        r = receipt.panel_table(["case"], [self.item])
        self.assertEqual(r["matched"], [])
        for k in s.MODELS[1:]:
            self.assertIsNone(r["by_model"][k]["passed"])

    def test_unmatched(self):
        for changed in (
            {"model": "fake"},
            {"tokens": 64001},
            {"seconds": 241},
            {"seconds": True},
            {"protocol": "x"},
            {"submitted": False},
            {"passed": 1},
            {"status": "timeout"},
        ):
            with self.assertRaises(ValueError):
                receipt.panel_table(["case"], [self.item | changed])
        with self.assertRaises(ValueError):
            receipt.panel_table(["case"], [self.item] * 2)
        with self.assertRaises(ValueError):
            receipt.panel_table(
                ["case"],
                [self.item, self.item | {"model": s.MODELS[1], "prompt": "other"}],
            )

    def test_matching(self):
        cases = [self.item, self.item | {"model": s.MODELS[1], "passed": False}]
        self.assertEqual(receipt.panel_table(["case"], cases)["matched"][0]["wins"], 1)
        self.assertEqual(receipt.panel_table(["case", "extra"], cases)["matched"], [])

    def test_unqualified_control_rejected(self):
        self.assertFalse(
            compare.eligible(
                {
                    "control": "starter",
                    "status": "timeout",
                    "diagnostic": {"passed": False},
                }
            )
        )
        self.assertFalse(
            compare.eligible(
                {"control": "starter", "status": "verdict", "passed": True}
            )
        )
        self.assertTrue(
            compare.eligible(
                {"control": "starter", "status": "verdict", "passed": False}
            )
        )
        for name in ("starter", "reference"):
            self.assertFalse(
                compare.eligible({"control": name, "status": "verdict", "passed": 0})
            )
        self.assertFalse(compare.eligible({"control": "paired", "status": "review"}))
        self.assertFalse(
            compare.eligible(
                {
                    "control": "identity",
                    "status": "metric",
                    "dual_pass": True,
                    "empty_value": 0.9,
                }
            )
        )
        controls = compare.checked_controls()
        self.assertTrue(
            all(
                compare.eligible(controls[key])
                for key in s.load(s.DATA / "memory.json")
            )
        )
        self.assertFalse(compare.eligible(controls["silicon/case_25004"]))
        self.assertFalse(compare.eligible(controls["silicon/case_22005"]))

    def test_external_receipts(self):
        k = "cvdp/" + s.cv.TASK
        fake = (
            "code",
            "t",
            {"input": {"prompt": "test"}, "output": {"context": {"top.v": ""}}},
        )
        tasks = {k: fake}
        with patch.object(
            compare,
            "load",
            return_value=[
                {"id": k, "input_hash": s.seal(s.public(fake)), "harness": "test"}
            ],
        ):
            plan = compare.freeze([k], tasks)
            row = {
                "model": s.MODELS[0],
                "id": k,
                "pin": plan["pin"],
                "prompt": plan["tasks"][k]["prompt"],
                "subscription_only": True,
                "session": "A",
                "answer": "module",
                "answer_sha256": s.digest("module"),
                "seconds": 1,
                "tokens": 5,
                "tools": 0,
                "turns": 1,
                "extra_spend": 0,
            }
            for override in (
                {"answer": "edited"},
                {"model": "other"},
                {"pin": "x"},
                {"subscription_only": False},
                {"extra_spend": 1},
                {"passed": True},
                {"turns": 2},
                {"tools": 1},
                {"tokens": 0},
            ):
                with self.assertRaises(ValueError):
                    compare.validate(row | override, plan)
            with self.assertRaises(ValueError):
                compare.regrade(plan, [row, row], tasks)
            with patch.object(
                runner, "grade", return_value={"status": "verdict", "passed": False}
            ):
                r = compare.regrade(plan, [row], tasks)
                self.assertFalse(r["receipts"][0]["passed"])
                self.assertFalse(r["summary"]["rankable"])

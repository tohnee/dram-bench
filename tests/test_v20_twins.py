"""One response tested twice is one observation. Never admit altered or missing receipts."""

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v20 import audit, panel, twins
from v20 import source as s


class PairedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idx = audit.index()
        cls.reference = {r["id"]: r for r in audit.lines(s.OUT / "controls.jsonl")}
        cls.prev = {
            r["id"]
            for r in audit.lines(s.OUT / "models.jsonl")
            + s.load(s.OUT / "timeout-probes.json")
        }
        cls.rows = audit.lines(s.OUT / "twins.jsonl")
        cls.check = next(i for i, r in enumerate(cls.rows) if "repeat" in r)
        cls.good = next(
            i
            for i, r in enumerate(cls.rows)
            if r.get("submitted")
            and r["cvdp"].get("passed")
            and r["verified"].get("passed")
        )
        cls.bad = next(i for i, r in enumerate(cls.rows) if not r["submitted"])

    def score(self, rows):
        return audit.twin_summary(rows, self.idx, self.reference, self.prev)

    def test_missing_effect_is_not_imputed(self):
        def row(name, a, b):
            return {
                "cvdp": {
                    "id": "cvdp/cvdp_copilot_" + name,
                    "status": "verdict" if a is not None else "incomplete",
                    "passed": a,
                },
                "verified": {
                    "status": "verdict" if b is not None else "no_valid_submission",
                    "passed": b,
                },
            }

        unknown = row("RAM_0003", None, None)
        outcome = audit.paired_sensitivity(
            [
                row("ram_0001", False, True),
                row("ram_0002", True, True),
                unknown,
                row("Other_0001", False, False),
            ]
        )
        self.assertEqual(outcome["design_name_groups"], 2)
        self.assertEqual(outcome["fully_decided_groups"], 1)
        self.assertEqual(outcome["paired_delta_pp"], 33.3333)
        self.assertEqual(outcome["planned_delta_pp_extremes"], [0, 50])
        self.assertIsNone(audit.paired_sensitivity([unknown])["paired_delta_pp"])
        self.assertEqual(
            audit.paired_sensitivity([unknown])["planned_delta_pp_extremes"],
            [-100, 100],
        )

    def test_counted_once(self):
        a = self.score(self.rows)
        self.assertEqual(len(self.rows), 224)
        self.assertEqual(
            a["fully_decided"],
            sum(a[k] for k in ["both_pass", "both_fail", "cvdp_only", "verified_only"]),
        )
        self.assertLessEqual(a["fully_decided"], a["usable_once"])
        self.assertFalse(a["independent_model_comparison"])
        self.assertEqual(
            a["cvdp_only"] + a["verified_only"], sum(a["reversed_replay"].values())
        )
        c = s.load(s.OUT / "summary.json")["coverage"]
        self.assertEqual(c["first_attempts"], 340 + a["requests"])
        self.assertEqual(c["usable_with_budget"], 336 + a["usable_once"])
        self.assertEqual(c["unattempted"] + c["version_slots_in_attempts"], 1264)
        self.assertEqual(
            c["first_attempts"],
            c["usable_with_budget"] + c["invalid"] + c["separate_smoke"],
        )

    def test_no_cherry_picking(self):
        for candidate in (self.rows[1:], self.rows[:-1] + [self.rows[0]]):
            with self.assertRaises(ValueError):
                self.score(candidate)
        r = self.rows[self.good]
        for diff in (
            {"prompt": "1" * 64},
            {"tokens": 64001},
            {"seconds": 241},
            {"model": s.MODELS[1]},
            {"quota": {}},
            {"answer": "raw"},
        ):
            rows = self.rows.copy()
            rows[self.good] = r | diff
            with self.assertRaises(ValueError):
                self.score(rows)
        rows = self.rows.copy()
        rows[self.bad] = rows[self.bad] | {
            "submitted": True,
            "answer": "9" * 64,
            "tokens": 1,
            "seconds": 1,
        }
        with self.assertRaises((KeyError, ValueError)):
            self.score(rows)

    def test_reverse_order_attestation(self):
        r = self.rows[self.check]
        for diff in (
            {"answer": "7" * 64},
            {"initial": "0" * 64},
            {"order": ["cvdp", "verified"]},
            {"cvdp": {"status": "verdict", "passed": 1, "log_hash": "4" * 64}},
        ):
            rows = self.rows.copy()
            rows[self.check] = r | {"repeat": r["repeat"] | diff}
            with self.assertRaises(ValueError):
                self.score(rows)
        rows = copy.deepcopy(self.rows)
        rows[self.check]["verified"]["harness"] = "f" * 64
        with self.assertRaises(ValueError):
            self.score(rows)
        rows = copy.deepcopy(self.rows)
        rows[self.check].pop("repeat")
        with self.assertRaises(ValueError):
            self.score(rows)

    def test_no_refire_after_interruption(self):
        k = "cvdp/mock"
        keys = {k: "a" * 64}
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(twins, "LOCK", Path(d) / "lock"),
            patch.object(panel.trial, "call") as call,
            patch.object(panel.trial, "quota") as quota,
            patch.object(panel.trial, "MODEL"),
            patch.object(panel.trial, "INSTRUCTION"),
        ):
            s.save(twins.LOCK, keys)
            s.save(
                Path(d) / (s.digest(k) + ".request"),
                {"protocol": s.seal(panel.protocol()), "prompt": keys[k], "id": k},
            )
            twins.collect(Path(d), {}, keys, 1)
            call.assert_not_called()
            quota.assert_not_called()

    def test_changed_input_or_passing_starter_excluded(self):
        k = "cvdp/mock"
        keys = [k, twins.other(k)]
        tasks = {key: ("code", "x", {"prompt": "A", "context": {}}) for key in keys}
        controls = {
            key: {"control": "starter", "status": "verdict", "passed": False}
            for key in keys
        }
        self.assertIn(k, twins.select(tasks, controls, []))
        self.assertFalse(twins.select(tasks, controls, [k]))
        controls[k]["passed"] = True
        self.assertFalse(twins.select(tasks, controls, []))
        controls[k]["passed"] = False
        tasks[k][2]["prompt"] = "B"
        self.assertFalse(twins.select(tasks, controls, []))


class FirstAnswerImport(unittest.TestCase):
    def test_identical_memory_results(self):
        from v20 import receipt

        frozen = s.load(s.DATA / "memory-import.json")
        p = frozen["plan"]
        original_keys = s.load(s.DATA / "memory.json")
        self.assertEqual(p["pin"], s.seal({k: x for k, x in p.items() if k != "pin"}))
        self.assertEqual(set(p["tasks"]), set(original_keys))
        self.assertEqual(
            p["grading_code"],
            {f.name: s.cv.sha(f) for f in (s.ROOT / "tools/v20").glob("*.py")},
        )
        controls = {r["id"]: r for r in audit.lines(s.OUT / "controls.jsonl")}
        first = {r["id"]: r for r in audit.lines(s.OUT / "models.jsonl")}
        replay = frozen["regraded"]
        self.assertEqual(len(replay["receipts"]), 14)
        for row in replay["receipts"]:
            k = row["id"]
            self.assertEqual(p["tasks"][k]["control"], s.seal(controls[k]))
            for field in (
                "input",
                "prompt",
                "protocol",
                "model",
                "answer",
                "status",
                "passed",
                "tokens",
                "submitted",
            ):
                self.assertEqual(row[field], first[k][field])
            self.assertTrue(audit.sig(row["log_hash"]))
        self.assertEqual(
            receipt.panel_table(original_keys, replay["receipts"]), replay["summary"]
        )
        self.assertFalse(replay["summary"]["matched"])
        for model in s.MODELS[1:]:
            self.assertIsNone(replay["summary"]["by_model"][model]["passed"])

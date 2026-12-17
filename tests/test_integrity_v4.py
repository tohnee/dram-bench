"""Audit regressions. The synthetic reports below are not model measurements."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v3 import bridge, engine, native, seedlog


def silicon():
    records = []
    for row in native.index("siliconbench"):
        seeds = [dict(seed=s, verdict="PASS") for s in row["seeds"]]
        records.append(
            dict(task_id=row["id"], seed_results=seeds, verdict="PASS", reward=1)
        )
    return dict(mode="candidate", total_tasks=94, results=records)


class ExternalEvidence(unittest.TestCase):
    def test_collision_and_nonfinite(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "input"
            for sample in ['{"a":{"v":0,"v":1}}', "NaN", "-Infinity", "1e999"]:
                with self.subTest(sample=sample), self.assertRaises(ValueError):
                    path.write_text(sample)
                    engine.read(path)

    def test_seed_identity(self):
        raw = silicon()
        row = raw["results"][0]
        for seed in [101, 404, 202.0, True]:
            row["seed_results"][1]["seed"] = seed
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                native.si_results(raw)
        row["seed_results"][1] = {"verdict": "PASS"}
        result = native.si_results(raw)
        self.assertEqual(result["observed"], 93)
        self.assertIsNone(result["mean_fraction"])
        with self.assertRaises(ValueError):
            bridge.imported(result, "mock", "pilot")

    def test_seed_text_conflict_and_wrong_mode(self):
        r = silicon()
        row = r["results"][0]
        row["seed_results"][1]["detail"] = "ok (seed=101)"
        with self.assertRaises(ValueError):
            native.si_results(r)
        row["seed_results"][1].pop("detail")
        row["mode"] = "oracle"
        with self.assertRaises(ValueError):
            native.si_results(r)

    def test_timeout_requires_review_not_zero(self):
        raw = silicon()
        row = raw["results"][0]
        row.update(verdict="FAIL", reward=0)
        row["seed_results"][-1]["verdict"] = "TIMEOUT"
        self.assertIsNone(native.si_results(raw)["rewards"][row["task_id"]])
        row.update(stage="policy", seed_results=[], policy_violations=["fixture"])
        self.assertEqual(native.si_results(raw)["rewards"][row["task_id"]], 0)
        row.pop("policy_violations")
        self.assertIsNone(native.si_results(raw)["rewards"][row["task_id"]])

    def test_static_rejection_precedes_simulation(self):
        raw = silicon()
        row = next(x for x in raw["results"] if x["task_id"] == "case_0013")
        failure = dict(verdict="FAIL", stage="compile", detail="compile failure")
        row.update(verdict="FAIL", stage="compile", reward=0, seed_results=[failure])
        self.assertEqual(native.si_results(raw)["rewards"]["case_0013"], 0)
        row["stage"] = failure["stage"] = "behavior"
        self.assertIsNone(native.si_results(raw)["rewards"]["case_0013"])

    def test_native_types_and_counters(self):
        for field, value in [
            ("total_tasks", 94.0),
            ("passed_tasks", 93),
            ("pass_rate_pct", 97.0),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                native.si_results(silicon() | {field: value})
        for field, value in [("reward", True), ("score", True), ("score", 0)]:
            raw = silicon()
            raw["results"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                native.si_results(raw)
        raw = {
            "benchmark": "Semiconductor Agent",
            "tasks": 197,
            "results": [],
            "pass": 0,
            "fail": 0,
            "verification_error": 0,
            "unverified": 197,
        }
        self.assertIsNone(native.mi_results(raw)["mean_fraction"])
        with self.assertRaises(ValueError):
            native.mi_results(raw | {"fail": False})

    def test_forged_fraction_and_denominator(self):
        result = native.si_results(silicon())
        for change in [
            dict(total=1, observed=1, rewards={"case_0013": 1}),
            dict(mean_fraction=0),
            dict(mean_fraction=True),
            dict(revision="other"),
            dict(metric="quality/100"),
            dict(rewards=result["rewards"] | {"case_0013": 0.25}),
            dict(incomplete={"case_0013": "requires review"}),
        ]:
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                bridge.imported(result | change, "mock", "pilot")

    def test_card_roundtrip_and_raw_card_bypass(self):
        # Exercise the exact command boundary between "card" and "evalforge --cards".
        result = native.si_results(silicon())
        card = bridge.imported(result, "mock", "pilot")
        self.assertEqual(bridge.card(**json.loads(json.dumps(card))), card)
        for change in [
            dict(rewards={"case_0013": 1}),
            dict(source="local-only"),
            dict(protocol="sealed/example"),
            dict(protocol="upstream-high"),
            dict(suite="debug"),
            dict(model="  "),
        ]:
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                bridge.card(**(card | change))

    def test_seed_capture(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            raw = b'{"verdict":"PASS"}'
            filename = "result_seed_101.json"
            (root / filename).write_bytes(raw)
            report = dict(task_id="case_0013", seed_results=[json.loads(raw)])
            seedlog.capture(report, "case_0013", root, root / "saved")
            self.assertEqual((root / "saved/case_0013" / filename).read_bytes(), raw)
            self.assertEqual(report["seed_results"][0]["seed"], 101)
            self.assertEqual(
                report["seed_results"][0]["artifact_sha256"],
                hashlib.sha256(raw).hexdigest(),
            )
            report["seed_results"] = [{"verdict": "FAIL"}]
            with self.assertRaises(ValueError):
                seedlog.capture(report, "case_0013", root, root / "changed")
            with self.assertRaises(ValueError):
                seedlog.instrument(b"unreviewed")


class ReplayEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = engine.validate()

    def rejected(self, alter):
        row = deepcopy(self.base)
        alter(row)
        with self.assertRaises(ValueError):
            list(bridge.engineering(row))

    def test_fixed_denominators_and_answer_digests(self):
        self.rejected(lambda r: r["suites"].pop())
        self.rejected(lambda r: r["suites"].append(r["suites"][0]))
        self.rejected(lambda r: r["answers"].pop("timing/r2.json"))
        self.rejected(lambda r: r["items"][0].update(cluster="new"))
        self.rejected(lambda r: r["items"][0].update(first=0))
        self.rejected(lambda r: r["manufacturing"]["A"].update(critical=0))

    def test_false_pass_even_with_updated_summary(self):
        def alter(r):
            r["items"][0].update(first=True, passed=True)
            r["suites"][0].update(first=3, passed=3)

        self.rejected(alter)

    def test_debug_and_eco_evidence(self):
        for case, change in [
            ("dv", lambda d: d["rounds"][0]["mutants"].pop("M0")),
            ("rtl", lambda d: d.update(probe={"invalid_probe": True})),
            ("timing", lambda d: d["rounds"][1]["slacks"][0].pop()),
            ("eco", lambda d: d["test"]["checks"][0]["steps"].pop()),
            ("E1", lambda d: d["A"]["lots"][0].update(escape=True)),
        ]:
            with self.subTest(case=case):
                self.rejected(
                    lambda r: change(
                        next(x["detail"] for x in r["items"] if x["id"] == case)
                    )
                )

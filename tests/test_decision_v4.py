"""Fabricated fixtures for the paired review gate, never model results."""
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v4 import decision as gate


def fixture(n=256):
    # Deliberately emulate externally certified fields to exercise both code paths.
    sample = gate.example()
    p, a, b = [sample[name] for name in ("plan", "candidate", "baseline")]
    p.update(cohort="sealed", sampling_reviewed=True, cases=[
        dict(id=gate.digest(i), source_family=gate.digest(["group", i]), critical=True)
        for i in range(n)
    ])
    for role, run in (("pass", a), ("fail", b)):
        run.update(plan_sha256=gate.freeze(p), rows=[
            dict(id=case["id"], outcome=role, evidence_sha256=gate.digest([role, i]))
            for i, case in enumerate(p["cases"])
        ])
    return p, a, b


def check(p, a, b):
    return gate.evaluate(p, a, b, gate.freeze(p))


def rebind(p, a, b):
    a["plan_sha256"] = b["plan_sha256"] = gate.freeze(p)
    return check(p, a, b)


class ReviewGate(unittest.TestCase):
    def test_review_never_grants_authorization(self):
        p, a, b = fixture()
        b["rows"].reverse()
        report = check(p, a, b)
        self.assertEqual(report["status"], "ready_for_review")
        self.assertFalse(report["production_authorized"])
        self.assertEqual(report["pairs"]["candidate_only"], 256)
        self.assertEqual(report["gain_range"], [1.0, 1.0])
        self.assertAlmostEqual(report["bounds"]["gain_lower"], 1 - math.sqrt(2 * math.log(60) / 256))
        self.assertAlmostEqual(report["bounds"]["pass_lower"], 1 - math.sqrt(math.log(60) / 512))

    def test_exact_risk_inversion_against_direct_binomial_sum(self):
        self.assertIsNone(gate.upper_risk(0, 0, .05))
        self.assertEqual(gate.upper_risk(10, 10, .05), 1)
        for n, k in [(1, 0), (10, 0), (10, 3), (10, 9), (50, 25), (99, 2), (250, 245)]:
            p = gate.upper_risk(k, n, .05 / 3)
            cdf = sum(math.comb(n, j) * p**j * (1-p)**(n-j) for j in range(k+1))
            self.assertAlmostEqual(cdf, .05/3, places=10)

    def test_tiny_zero_risk_is_not_enough(self):
        self.assertIn("risk_cap_not_established", check(*fixture(202))["reasons"])
        self.assertEqual(check(*fixture(203))["status"], "ready_for_review")
        p, a, b = fixture(203)
        p["policy"]["comparisons"] = 4
        self.assertIn("risk_cap_not_established", rebind(p, a, b)["reasons"])

    def test_cluster_weight_and_denominator(self):
        p, a, b = fixture(6)
        for row in p["cases"][1:5]:
            row["source_family"] = p["cases"][0]["source_family"]
        a["rows"][-1]["outcome"] = "fail"
        result = rebind(p, a, b)
        self.assertEqual(result["families"], 2)
        self.assertEqual(result["critical_families"], 2)
        self.assertEqual(result["candidate"]["family_pass_range"], [.5, .5])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["bounds"])

    def test_complete_manifest_and_unresolved_rows(self):
        p, a, b = fixture(10)
        a["rows"].pop()
        a["rows"][2]["outcome"] = "tool_error"
        b["rows"][2]["outcome"] = "pass"
        r = check(p, a, b)
        self.assertEqual(r["candidate"]["counts"]["missing_record"], 1)
        self.assertEqual(r["candidate"]["family_pass_range"], [.8, 1])
        self.assertEqual(r["candidate"]["risk_family_count_range"], [0, 2])
        self.assertEqual(r["pairs"], {"candidate_only": 8, "baseline_only": 0, "pending": 2})
        self.assertIn("candidate_incomplete", r["reasons"])
        self.assertIsNone(r["bounds"])

    def test_critical_failure_and_no_answer_are_distinct(self):
        p, a, b = fixture()
        for i, status in enumerate(["no_answer", "model_timeout", "abstain", "critical_failure"]):
            a["rows"][i]["outcome"] = status
        r = check(p, a, b)
        self.assertEqual(r["candidate"]["risk_family_count_range"], [4, 4])
        self.assertEqual(r["candidate"]["observed_critical_failures"], 1)
        self.assertEqual(r["candidate"]["family_pass_range"][0], 252/256)
        self.assertIn("risk_cap_not_established", r["reasons"])
        p["cases"][3]["critical"] = False
        self.assertEqual(rebind(p, a, b)["status"], "protocol_violation")

    def test_fail_closed_on_violation_or_no_risk_cases(self):
        p, a, b = fixture()
        for row in p["cases"]:
            row["critical"] = False
        self.assertIn("few_critical_families", rebind(p, a, b)["reasons"])
        b["rows"][0]["outcome"] = "violation"
        self.assertEqual(check(p, a, b)["status"], "protocol_violation")

    def test_insufficient_gain_and_weak_absolute_pass_rate(self):
        p, a, b = fixture()
        for row in b["rows"]:
            row["outcome"] = "pass"
        self.assertIn("gain_not_established", check(p, a, b)["reasons"])
        for row in a["rows"]:
            row["outcome"] = "fail"
        self.assertIn("pass_lower_below_floor", check(p, a, b)["reasons"])

    def test_cannot_move_goalposts_or_submit_different_protocol(self):
        p, a, b = fixture(2)
        old = gate.freeze(p)
        p["policy"]["min_gain"] = 0
        with self.assertRaises(ValueError):
            gate.evaluate(p, a, b, old)
        with self.assertRaises(ValueError):
            check(p, a, b)
        b["protocol_sha256"] = gate.digest("changed")
        with self.assertRaises(ValueError):
            rebind(p, a, b)

    def test_no_exposed_tasks_or_families(self):
        for field in ("source_family", "id"):
            p, _, _ = fixture(4)
            p["cases"][1][field] = p["excluded"][0][field]
            with self.assertRaises(ValueError):
                gate.freeze(p)

    def test_strict_types_and_evidence_binding(self):
        for field, value in [("comparisons", True), ("min_pass", float("nan")), ("alpha", 1.0)]:
            p, _, _ = fixture(2)
            p["policy"][field] = value
            with self.assertRaises(ValueError):
                gate.freeze(p)
        for field, value in [("outcome", True), ("outcome", "success"), ("id", gate.digest(0)),
                             ("evidence_sha256", gate.digest(["fail", 1]))]:
            p, a, b = fixture(2)
            a["rows"][1][field] = value
            with self.assertRaises(ValueError):
                check(p, a, b)

    def test_cli_never_promotes_synthetic_example(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cmd = [sys.executable, "-B", gate.__file__]
            files = [root / n for n in ("plan", "candidate", "baseline")]
            for f in files:
                f.write_bytes(subprocess.check_output(cmd + ["example", f.name]))
            h = subprocess.check_output(cmd + ["freeze", files[0]], text=True).strip()
            result = subprocess.run(cmd + ["check", *files, "--sha256", h], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(b"not_sealed", result.stdout)
            files[0].write_text('{"id":1,"id":2}')
            result = subprocess.run(cmd + ["freeze", files[0]], capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"duplicate JSON key", result.stderr)


if __name__ == "__main__":
    unittest.main()

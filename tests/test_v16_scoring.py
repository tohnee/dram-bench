"""Adversarial controls for reviewed scoring failures."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import encode, read, sha
from v15 import audit
from v16 import devices, evidence, metrics, stimuli


class TestRisk(unittest.TestCase):
    def test_degenerate(self):
        self.assertIsNone(metrics.measures([1], [1])["residual"])
        self.assertIsNone(metrics.measures([0], [0])["miss_rate"])
        self.assertIsNone(metrics.rank([1], [0], 1)["AP"])
        self.assertIsNone(metrics.rank([1], [1], 0)["precision"])

    def test_unordered_ties(self):
        for y in [[1, 0, 0, 1], [0, 1, 1, 0]]:
            r = metrics.rank([0.1] * 4, y, 1)
            self.assertEqual((r["AP"], r["hits"], r["recall"]), (0.5, 0.5, 0.25))
        self.assertEqual(metrics.rank([1, 0, 0], [0, 1, 1], 1)["AP"], 2 / 3)

    def test_zero_score_is_not_a_probability_proof(self):
        for metric in (metrics.measures([1 / 9], [1]), metrics.measures([0.15], [0])):
            evidence.compatible(metric, 1, metric["positive"])
            metric["brier"] = 0
            with self.assertRaises(ValueError):
                evidence.compatible(metric, 1, metric["positive"])

    def test_no_bool_nonfinite_fraction(self):
        for p, y in [
            ([True], [1]),
            ([float("nan")], [0]),
            ([0.5], [True]),
            ([0.1], [0.5]),
            ([], [0]),
        ]:
            with self.assertRaises(ValueError):
                metrics.measures(p, y)

    def test_impossible_legacy_scores(self):
        base = read("results/v15/scores.json")["models"]["gpt-6.3-astra"]["ticket"][
            "metrics"
        ]
        ref = base["by_group"]
        audit.verify_score(base, ref)
        for field, key, value in [
            ("counts", "brier", 0),
            ("foregone_risk", "50", -17),
            ("macro", "brier", 0),
            ("counts", "escape", -1),
        ]:
            s = copy.deepcopy(base)
            s[field][key] = value
            with self.assertRaises(ValueError):
                audit.verify_score(s, ref)

    def test_masks(self):
        t = next(iter(read("results/v15/sensitivity.json").values()))["250"]
        r = {
            "status": "ok",
            "metrics": t["metrics"],
            "predictions": t["predictions"],
            "prediction_hash": sha(encode(t["predictions"])),
        }
        audit.validate_submission("maps", r)
        for k in ("ticket", "rtl"):
            with self.assertRaises(ValueError):
                audit.validate_submission(k, r)
        with self.assertRaises(ValueError):
            audit.validate_submission("maps", {**r, "prediction_hash": "0" * 64})
        del r["predictions"]
        with self.assertRaises(ValueError):
            audit.validate_submission("maps", r)
        audit.validate_submission("maps", {"status": "invalid_prediction"})

    def test_nested_rank_and_flags(self):
        s = read("results/v15/scores.json")["models"]["gpt-6.3-astra"]["ticket"][
            "metrics"
        ]
        for key, invalid in [("ties", -17), ("diagnostic_only_if_perfect", True)]:
            trial = copy.deepcopy(s)
            next(iter(trial["by_group"].values()))[key] = invalid
            with self.assertRaises(ValueError):
                audit.verify_score(trial, s["by_group"])
        group = next(iter(s["by_group"].values()))
        self.assertEqual(group["bad"], 2)
        # At 25% two positives now, at 50% only one. Each cell in isolation
        # would be possible, even when the macro mean is recomputed.
        q = group["quota"]["25"]
        q["avoidable_risk"] = q["risk"] = round(2 / q["released"], 8)
        from statistics import mean

        s["foregone_risk"]["25"] = mean(
            b["quota"]["25"]["avoidable_risk"] for b in s["by_group"].values()
        )
        with self.assertRaises(ValueError):
            audit.verify_score(s, s["by_group"])

    def test_new_design(self):
        scores = stimuli.analyze()
        self.assertEqual(scores["old"]["saturating"], 2232)
        self.assertEqual(scores["new"]["saturating"], 16)
        self.assertTrue(scores["new"]["reference"]["delivered"])
        guesses = [{"index": i, "faults": list(range(1, 18))} for i in range(2)]
        self.assertFalse(stimuli.grade(stimuli.tasks(), guesses)["delivered"])
        with self.assertRaises(ValueError):
            stimuli.grade(stimuli.tasks(), [guesses[0]] * 2)

    def test_suppliers(self):
        self.assertEqual(devices.verify()["hot_positive_cells"], 144)
        self.assertEqual(evidence.registry()["优先重验"], 11)
        self.assertEqual(sum(evidence.registry().values()), 191)

    def test_single_alarm_cannot_vanish_inside_budget(self):
        data = read("results/v16/pilot.json")["records"]
        ticket = data["0-gpt-6.3-astra"]["scores"]["ticket"]
        a = ticket["disjoint_v6"]
        a.update(hits=0, precision=0, recall=0)
        with self.assertRaises(ValueError):
            evidence.validate_ticket(ticket)
        a.update(hits=1, precision=1 / 15, recall=1, AP=0.12345)
        with self.assertRaises(ValueError):
            evidence.validate_ticket(ticket)

    def test_replay_guard(self):
        x = read("results/v16/pilot.json")
        h = read("results/v16/host.json")
        self.assertEqual(
            evidence.collect(x, h), read("results/v16/summary.json")["panel"]
        )
        for mutation in ["late", "duplicate", "spend", "injected"]:
            a, b = copy.deepcopy(x), copy.deepcopy(h)
            done = [r for r in a["records"].values() if r["status"] == "ok"]
            if mutation == "late":
                b["decisions"]["issued"] = b["end"]
            elif mutation == "duplicate":
                done[1]["receipt"] = done[0]["receipt"]
            elif mutation == "spend":
                done[0]["request"]["credits"] = True
            else:
                done[0]["text"] = "private"
            with self.assertRaises(ValueError):
                evidence.collect(a, b)

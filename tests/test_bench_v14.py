"""No services, external dependencies, private records, or production labels."""

import sys
import unittest
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import digest, encode, read
from v14 import (
    appendix,
    audit,
    cohort,
    dwc,
    evidence,
    inputs,
    panel,
    prospective,
    risk,
    transfer,
)


class ScoreTests(unittest.TestCase):
    def test_nothing_released(self):
        c = risk.counts([(1, 0), (1, 1)])
        self.assertIsNone(c["risk_released"])
        self.assertEqual(c["utility"], 0)
        self.assertEqual(c["false_hold"], 1)

    def test_loss_threshold(self):
        c = risk.counts([(1 / 9, 1), (0, 0), (0.12, 0)])
        self.assertEqual((c["release"], c["escape"], c["miss_bad"]), (2, 1, 1))
        self.assertAlmostEqual(c["utility"], -7 / 3)
        self.assertEqual(c["risk_released"], 0.5)
        self.assertEqual(c["false_hold"], 0.5)

    def test_matched_coverage_fractional(self):
        v = [(0, 0), (0.3, 1), (0.3, 0), (0.3, 1), (1, 1)]
        self.assertAlmostEqual(risk.at_half(v), 1 / 3)
        self.assertEqual(risk.at_half(v[::-1]), risk.at_half(v))

    def test_equal_groups_not_pooled(self):
        x = [{"group": k, "y": [0]} for k in "aabbbb"]
        r = risk.metrics("curve", x, [[1]] * 2 + [[0]] * 4)
        self.assertEqual(r["macro"]["brier"], 0.5)
        self.assertAlmostEqual(r["counts"]["brier"], 1 / 3)
        r["counts"]["escape"] = 1
        with self.assertRaises(ValueError):
            audit.validate(r, r["by_group"])

    def test_invalid_values(self):
        for x in [True, float("nan"), -1, 1.01, float("inf"), "0"]:
            self.assertFalse(risk.valid([x], 1))
        self.assertFalse(risk.valid([], 1))

    def test_budget_and_separation(self):
        s = panel.check()
        self.assertEqual((s["live"], s["unissued"]), (48, 12))
        self.assertEqual(s["budget"]["extra_spend"], 0)
        self.assertEqual(len({tuple(row) for row in s["order"]}), 9)
        self.assertFalse(set(transfer.NEW.values()) & set(inputs.SETS.values()))
        self.assertEqual(len(prospective.replay()["windows"]), 2)

    def test_labels_and_reserve_not_published(self):
        for m in read(inputs.R / "scores.json")["models"].values():
            self.assertNotIn("predictions", m["traffic"])
            self.assertNotIn("text", m["curve"])

    def test_incomplete_pair(self):
        s = audit.replay()
        self.assertIsNone(s["tracks"]["row"]["scores"]["gpt-6.2-astra"])
        self.assertEqual(sum(p["holm"] is None for p in s["paired"]), 2)
        self.assertEqual([audit.needed(p) for p in [0.01, 0.001]], [299, 2995])

    def test_worst_tie(self):
        self.assertEqual(inputs.worst([[4]] * 32), [1] * 8 + [0] * 24)

    def test_offline(self):
        r = evidence.verify()
        self.assertEqual((r["valid"], r["requests"]), (8, 9))
        self.assertEqual(r["inventory"]["pending_all"], 71)
        self.assertFalse(r["rankable"])
        self.assertTrue(all(v is None for v in r["natural_die_failures"].values()))


class HardwareTests(unittest.TestCase):
    def test_nontrivial_permutations(self):
        g = {"M": 2, "K": 3, "N": 5}
        a = appendix.accesses(g, g, "NKM")
        self.assertEqual(a, appendix.accesses(g, g, "NKM", True))
        self.assertNotEqual(a, appendix.accesses(g, g, "KMN"))

    def test_unsupported_answer(self):
        gold = ["etch", ["a", "b"]]
        self.assertTrue(
            appendix.judge({"diagnosis": "etch", "evidence": ["b", "a"]}, gold)
        )
        self.assertFalse(
            appendix.judge({"diagnosis": "etch", "evidence": ["b", "b"]}, gold)
        )
        self.assertFalse(
            appendix.judge({"diagnosis": "hold", "evidence": ["a"]}, ["hold", []])
        )

    def test_axi_partial_stalled(self):
        c = 1, 1, 1, 0x23
        self.assertTrue(dwc.check(c, [(256, 1, 0, 0xF123)] * 2))
        self.assertFalse(dwc.check(c, [(256, 1, 0, 0xF123), (256, 1, 0, 0xF023)]))
        for v in [(256, 1, 0, 0x22), (1, 1, 0, 0x23), (256, 0, 0, 0x23)]:
            self.assertFalse(dwc.check(c, [v] * 2))

    def test_masking(self):
        t = read(inputs.R / "timing.json")
        self.assertEqual(t["ddr_minima"]["native"]["early"], 24)
        for r in t["hbm"]:
            self.assertEqual(r["minus_one_ck"]["nWR"] != r["pre"], r["limiter"] == "wr")
            self.assertEqual(
                r["minus_one_ck"]["nRTP"] != r["pre"], r["limiter"] == "rd"
            )
        self.assertEqual(t["detected"], 20)

    def test_paths(self):
        c = read(inputs.R / "constraints.json")["max_slack_ns"]
        self.assertEqual(c["base"], c["same"])
        self.assertIsNone(c["omit_refresh"]["refresh"])
        self.assertEqual(c["omit_band"]["state"], c["base"]["state"])
        self.assertAlmostEqual(c["multi"]["temperature"] - c["base"]["temperature"], 3)


class CohortTests(unittest.TestCase):
    def setUp(self):
        import test_bench_v13

        base = test_bench_v13.CarrierTests()
        base.setUp()
        self.addCleanup(base.doCleanups)
        self.x = base.x
        self.root = base.root
        self.plan = {
            "scope": "prospective-UE",
            "horizon_hours": 9,
            "unexposed": True,
            "roster_frozen": True,
            "decisions": [
                {
                    "decision_hour": 10,
                    "feature_end_hour": 10,
                    "die": f"d{i}",
                    "release": i != 3,
                }
                for i in range(1, 4)
            ],
        }
        self.ref = base.ref

    def test_bounds_enumerated(self):
        for seq in product([True, False, None], repeat=3):
            for act in product([False, True], repeat=3):
                pairs = list(zip(act, seq))
                r = cohort.bounds(pairs)
                for key in ["risk_identification_interval", "escape_fraction_all_UE"]:
                    values = []
                    for fill in product([False, True], repeat=seq.count(None)):
                        it = iter(fill)
                        y = [v if v is not None else next(it) for v in seq]
                        denom = sum(act) if key.startswith("risk") else sum(y)
                        if denom:
                            values.append(
                                round(sum(a and b for a, b in zip(act, y)) / denom, 8)
                            )
                    self.assertEqual(
                        r[key], [min(values), max(values)] if values else [None, None]
                    )

    def test_collapsed_ue_and_followup(self):
        q = cohort.evaluate(self.x, self.plan)["products"]
        self.assertEqual(q["HBM4"]["confirmed_escapes"], 1)
        self.assertEqual(q["HBM4"]["carriers"], 1)
        self.assertEqual(q["HBM3"]["risk_identification_interval"], [0, 0])
        self.plan["horizon_hours"] = 10
        q = cohort.evaluate(self.x, self.plan)["products"]
        self.assertEqual(q["HBM3"]["risk_identification_interval"], [0, 1])

    def test_cross_product_site(self):
        self.x["roster"][2]["site"] = " S1 "
        with self.assertRaises(ValueError):
            cohort.evaluate(self.x, self.plan)

    def test_duplicate_decision(self):
        self.plan["decisions"][1]["die"] = "Ｄ１"
        with self.assertRaises(ValueError):
            cohort.evaluate(self.x, self.plan)

    def test_future_feature(self):
        self.plan["decisions"][0]["feature_end_hour"] = 11
        with self.assertRaises(ValueError):
            cohort.evaluate(self.x, self.plan)

    def test_already_failed(self):
        self.plan["decisions"][1]["decision_hour"] = 11
        with self.assertRaises(ValueError):
            cohort.evaluate(self.x, self.plan)

    def test_missing(self):
        self.plan["decisions"].pop()
        with self.assertRaises(ValueError):
            cohort.evaluate(self.x, self.plan)

    def test_complete_private_bundle_and_tamper(self):
        def save(name, x):
            f = self.root / name
            f.write_bytes(encode(x))
            return {"file": name, "sha256": digest(f)}

        for d in self.plan["decisions"]:
            d["snapshot"] = save(
                "s" + d["die"],
                {"die": d["die"], "as_of_hour": 10, "features": [0.1, 2]},
            )
        pin = save("field.json", self.x)["sha256"]
        self.plan["precommit"] = save(
            "lock", {k: self.plan[k] for k in ("scope", "decisions", "horizon_hours")}
        )
        self.plan["review"] = self.ref("opinion")
        self.plan["field_sha256"] = pin

        def run():
            return cohort.audit(
                self.root, pin, save("release.json", self.plan)["sha256"]
            )

        self.assertEqual(run()["enterprise"], "pending")
        self.plan["decisions"][0]["release"] = False
        with self.assertRaises(ValueError):
            run()


class PublicLabTests(unittest.TestCase):
    def test_budget_repeated_case_rejected(self):
        from v14 import lab

        self.assertEqual(lab.dwc([0])["detected"], 8)
        for invalid in [[0, 0], [1, 2, 3, 4], [True], [48]]:
            with self.assertRaises(ValueError):
                lab.dwc(invalid)

    def test_absent_path_different_from_zero(self):
        from v14 import lab

        m = read(inputs.R / "constraints.json")["max_slack_ns"]
        stub = {k: dict.fromkeys(row, 0) for k, row in m.items() if k != "base"}
        self.assertEqual(lab.sta(stub)["omit_input"], 3)
        stub["omit_input"]["temperature"] = None
        self.assertEqual(lab.sta(stub)["omit_input"], 4)

    def test_tied_quadrants(self):
        from v14 import lab

        self.assertEqual(
            lab.quadrant([1, 2, -1], [-1, 2, 1]),
            {"n": 3, "exact": 1, "decided_on_tie": 1, "abstained_on_unique": 1},
        )
        with self.assertRaises(ValueError):
            lab.quadrant([True], [1])


class TraceTests(unittest.TestCase):
    def test_replayed_labels(self):
        from v14 import traced

        obj = read(traced.OBS)
        self.assertEqual(traced.grade(obj), read(inputs.R / "traced.json"))

    def test_shuffled_records_and_repeated_id(self):
        from v14 import traced

        obj = read(traced.OBS)
        obj["records"][:72] = reversed(obj["records"][:72])
        self.assertEqual(traced.grade(obj), read(inputs.R / "traced.json"))
        obj["records"][1] = obj["records"][0]
        with self.assertRaises(ValueError):
            traced.grade(obj)

    def test_cannot_change_baseline_second_window(self):
        from v14 import traced

        obj = read(traced.OBS)
        obj["records"][-1][2] += 1
        with self.assertRaises(ValueError):
            traced.grade(obj)

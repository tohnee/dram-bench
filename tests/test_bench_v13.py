"""Public regression tests. All unit fixtures are invented, never sealed observations."""

import itertools
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import digest, encode, read
from v12.events import MODELS
from v13 import (
    analysis,
    evidence,
    followup,
    gate,
    lineage,
    mixed,
    panel,
    timing,
    witness,
)
from v13 import policy as p
from v13.panel import R


def act(k, row, *sequence):
    actions = iter(sequence)
    return p.episode(k, row, lambda _: next(actions, None))


class Diagnosis(unittest.TestCase):
    def setUp(self):
        self.x = {
            "phase": 0,
            "prior": [1, 1],
            "predict": [[0], [1]],
            "fix": [2, 4],
            "cost": [2],
            "left": 4,
        }
        self.r = {
            "initial": self.x,
            "actual": 1,
            "after": [[0, 1, 20, 0], [1, 1, 20, 2], [2, 1, 20, 0]],
        }

    def test_no_lucky_repair(self):
        r = act("route", self.r, [1, 4], [3])
        self.assertEqual((r["utility"], r["outcome"]), (-120, "unsupported"))
        self.assertEqual(act("route", self.r, [0, 0], [1, 4], [2])["utility"], -122)

    def test_unanimity_not_singleton(self):
        self.x["fix"] = [4, 4]
        self.assertEqual(p.route_dp(dict(self.x, history=[])), (100, [1, 4]))
        self.assertEqual(act("route", self.r, [1, 4], [3])["utility"], 100)

    def test_irreducible_only_if_same_vector_different_remedy(self):
        self.assertEqual(act("route", self.r, [-1])["utility"], 0)
        self.x["predict"] = [[0], [0]]
        self.assertEqual(act("route", self.r, [-1])["utility"], 35)
        self.assertEqual(p.route_dp(dict(self.x, history=[])), (35, [-1]))
        self.x["fix"] = [2, 2]
        self.assertEqual(act("route", self.r, [-1])["utility"], 0)

    def test_disposition_requires_all_three_conditions(self):
        self.assertEqual(p.route_dp(dict(self.x, history=[])), (98, [0, 0]))
        self.assertEqual(
            p.episode("route", self.r, p.route_rule)["outcome"], "quarantine"
        )
        self.r["after"][1][1] = 0
        self.r["after"].append([1, 1, 19, 1])
        self.assertEqual(
            act("route", self.r, [0, 0], [1, 4], [-1])["outcome"], "incomplete"
        )
        self.r["after"].append([1, 1, 20, 0])
        self.assertEqual(
            act("route", self.r, [0, 0], [1, 4], [2])["outcome"], "release"
        )
        self.r["after"].insert(0, [2, 1, 20, 1])
        self.assertEqual(p.valid_after(self.r["after"]), [3])

    def test_budget_and_action_types(self):
        for a in [[False, 0], [0, True], [0, -1], [0, 1], [], None]:
            self.assertEqual(act("route", self.r, a)["outcome"], "invalid")
        self.assertEqual(act("route", self.r, [0, 0], [0, 0])["utility"], -122)
        self.x["left"] = 1
        self.assertEqual(act("route", self.r, [0, 0])["utility"], -120)

    def test_design_enumeration(self):
        x = {"weights": [1, 1], "p": [[10], [90]], "cost": [2], "budget": 2}
        leaves = [[-1], [1, 0], [1, 1]]
        trees = leaves + [[0, 0, l, r] for l, r in itertools.product(leaves, repeat=2)]
        value, tree = p.design_dp(x)
        self.assertEqual(value, 62)
        self.assertEqual(max(p.score_tree(x, t)["utility"] for t in trees), value)
        self.assertEqual(p.score_tree(x, tree)["utility"], value)
        x["p"] = [[50], [50]]
        self.assertEqual(p.design_dp(x), (0, [-1]))

    def test_even_rare_paths_checked(self):
        x = {"weights": [1], "p": [[1, 1]], "cost": [2, 1], "budget": 2}
        for bad in [[0, 0, [-1], [-1]], [0, 1, [-1], [-1]], [1, False], [1, 2], []]:
            self.assertEqual(p.score_tree(x, [0, 0, [-1], bad])["utility"], -300)
        x["budget"] = 3
        self.assertEqual(
            p.score_tree(x, [0, 0, [-1], [0, 1, [-1], [-1]]])["spent"], 2.01
        )

    def test_unstable_guest(self):
        with patch.object(
            panel.blind,
            "guest",
            side_effect=[{"outputs": [[-1]]}, {"outputs": [[0, 0]]}],
        ):
            self.assertEqual(
                panel.grade("route", [self.r], "function solve(x){return [-1];}")[0][
                    "outcome"
                ],
                "invalid",
            )


class HostTests(unittest.TestCase):
    def setUp(self):
        self.r = {
            "initial": {"target": 10, "options": [[4, 4, 9]] * 6},
            "test": [[12, 9, 10]] * 6,
            "verify": [[8, 9, 10, 12, 99]] * 6,
        }

    def test_confirm_gate(self):
        self.assertEqual(p.live_bound(self.r), 87)
        self.assertEqual(witness.replay(self.r, [[0, 0], [1, 0]])["utility"], 87)
        self.r["verify"] = [[8, 9, 10, 13, 13]] * 6
        self.assertEqual(p.live_bound(self.r), 0)
        self.assertEqual(witness.replay(self.r, [[0, 0], [1, 0]])["utility"], -104)
        self.assertFalse(p.passes(10, [8, 9, 11, 11, 11]))

    def test_no_unseen_confirmation(self):
        def choose(x):
            self.assertNotIn("verify", x)
            self.assertNotIn("test", x)
            return [0, 2] if not x["history"] else [-1]

        self.assertEqual(p.episode("rescue", self.r, choose)["utility"], -4)
        self.r["test"] = [[10, 11, 11]] * 6
        self.assertEqual(act("rescue", self.r, [0, 1], [1, 1])["outcome"], "invalid")

    def test_witness_rejects_incomplete_or_extra_traces(self):
        for seq in [
            [],
            [[1, 0]],
            [[0, 2], [0, 2]],
            [[-1], [-1]],
            [[0, i] for i in range(4)],
        ]:
            with self.assertRaises(ValueError):
                witness.replay(self.r, seq)

    def test_host_public_counterfactuals(self):
        cases = followup.episodes()
        self.assertEqual(len(cases), 60)
        self.assertTrue(
            all(
                len(r["verify"]) == 6 and all(len(t) == 5 for t in r["verify"])
                for r in cases
            )
        )
        self.assertEqual(sum(p.live_bound(r) > 0 for r in cases), 42)
        self.assertEqual(followup.report()["spread"], 27)
        self.assertEqual(witness.audit(), read(R / "witness.json"))


class Controls(unittest.TestCase):
    def setUp(self):
        self.c = read(R / "controls.json")
        self.raw = read(R / "panel.json")
        self.answer = self.raw["models"][MODELS[0]]

    def test_gate_is_prospective_and_zero_weight(self):
        ref = [t["reference"] for t in self.c["design"]]
        design = self.answer["design"]["scores"]
        prior = read(panel.BASE)["models"][MODELS[0]]
        self.assertEqual(gate.qualify(prior, design, ref)["weight"], 0)
        prior["repair"]["points"][1] = True
        self.assertFalse(gate.qualify(prior, design, ref)["pass_gate"])
        prior["repair"]["points"][1] = 1
        design[-1]["utility"] -= 0.01
        self.assertFalse(gate.qualify(prior, design, ref)["comparison_tracks"])
        with self.assertRaises(ValueError):
            gate.qualify(prior, design[:-1], ref)

    def test_no_fabricated_zero_when_missing(self):
        self.answer["design"] = {"status": "missing"}
        result = analysis.report(self.raw, self.c)
        self.assertIsNone(result["tracks"]["design"]["spread_cases"])
        self.assertIsNone(result["tracks"]["design"]["models"][MODELS[0]])
        self.assertEqual(result["requests"], 8)

    def test_malformed_receipts_and_cost(self):
        r = self.answer["rescue"]
        for obj, key, value in [
            (r, "tokens", 64001),
            (r, "receipt", self.answer["design"]["receipt"]),
            (r["request"], "ordinary", False),
            (r["scores"][0], "spent", 3),
        ]:
            with patch.dict(obj, {key: value}), self.assertRaises(ValueError):
                analysis.report(self.raw, self.c)

    def test_no_scoring_after_quota_failure(self):
        r = self.answer["rescue"]
        with patch.dict(r, {"status": "over_budget"}), self.assertRaises(ValueError):
            analysis.report(self.raw, self.c)

    def test_multi_label(self):
        out = mixed.score([3, 3, 6], [1, 3, 6])
        self.assertEqual(
            (out["exact"], out["micro_f1"], out["macro_set_recall"]),
            (2, round(10 / 11, 7), 0.75),
        )
        for mask in [[1, 1], [], [-1], [True], [256]]:
            with self.assertRaises(ValueError):
                mixed.score([1], mask)

    def test_mode_specific_timing(self):
        rows = read(R / "timing.json")["rows"]
        s = timing.summary(rows)
        self.assertEqual(
            (len(rows), s["probes"], s["unique_mutations"], s["detected"]),
            (93, 279, 138, 125),
        )
        diff = [r for r in rows if r["default"] != r["adjusted"]]
        self.assertEqual({r["mode"] for r in diff}, {"RMW"})
        self.assertEqual({r["gap"] for r in diff}, {48, 56})
        self.assertTrue(all(r["adjusted"] == "011" for r in rows))
        self.assertEqual(timing.summary(rows * 2)["unique_mutations"], 138)

    def test_partial_means_partial(self):
        idx = evidence.index()
        self.assertEqual((idx["full_original"], len(idx["pending_p1"])), (0, 6))
        self.assertEqual(read(R / "fin.json")["bounds"][2]["uncertain"], [33])
        self.assertEqual(read(R / "shift.json")["instrument_runs"], 0)
        s = read(R / "constraint.json")
        self.assertEqual(sum(x["accepted"] for x in s["probes"].values()), 1)
        self.assertEqual(s["official_tasks"], 0)
        self.assertEqual(read(R / "mixed.json")["vqa_original_tasks"], 0)
        self.assertFalse(evidence.verify()["hidden_inputs_verified"])


class CarrierTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

        def ref(name):
            p = self.root / name
            p.write_bytes(("unit-test-only " + name).encode())
            return {"file": name, "sha256": digest(p)}

        self.ref = ref
        units = []
        rows = []
        for i, fam in enumerate(["DDR5", "HBM3", "HBM4", "HBM4"]):
            j = min(i, 2)
            units.append(
                {
                    "family": fam,
                    "unit": "die",
                    "mode": "field",
                    "split": "dev" if not i else "test",
                    "start_hour": 10 if i else 0,
                    "stop_hour": 20 if i else 10,
                    "die": f"d{i}",
                    "part": f"p{j}",
                    "site": f"s{j}",
                    "lot": f"l{j}",
                    "design": f"de{j}",
                    "carrier_type": "stack" if i else "module",
                    "carrier": f"c{j}",
                    "position": i - j,
                    "mapping": ref(f"mapping{j}"),
                }
            )
        for a in range(2):
            rows.append(
                {
                    "alert": str(a),
                    "incident": "event",
                    "family": "HBM4",
                    "die": "d2",
                    "hour": 11,
                    "closed_hour": 24,
                    "severity": "UE",
                    "injected": False,
                    "exposed": False,
                    "closure": ref("close"),
                    "closure_digest": ref("close")["sha256"],
                    "trace": ref("trace"),
                    "resolution": "die",
                    "independent_review": True,
                    "carrier": "c2",
                    "position": 0,
                }
            )
        self.x = {
            "scope": "field-audit",
            "roster_complete": True,
            "unit_mapping_reviewed": True,
            "as_of_hour": 25,
            "cutoff_hour": 10,
            "rights": ref("rights"),
            "roster_evidence": ref("roster"),
            "adjudication": ref("review"),
            "roster": units,
            "events": rows,
        }

    def inspect(self):
        f = self.root / "field.json"
        f.write_bytes(encode(self.x))
        return lineage.inspect(self.root, digest(f))

    def test_unaffected_sibling_and_duplicate_alerts(self):
        v = self.inspect()
        self.assertEqual(
            (v["carriers"], v["duplicates_collapsed"], v["distinct_trace_files"]),
            (3, 1, 1),
        )
        self.assertEqual(v["audit"]["test/HBM4"]["die_hours"], 20)
        self.assertEqual(v["audit"]["test/HBM3"]["incidents"], 0)
        self.assertFalse(v["authorization_verified"])
        self.assertEqual(v["enterprise"], "pending")

    def test_stack_or_aggregate_not_die(self):
        for changes in [
            {"resolution": "module"},
            {"independent_review": False},
            {"position": 1},
            {"family": "HBM3"},
            {"exposed": True},
            {"injected": True},
            {"trace": self.ref("close")},
        ]:
            with (
                patch.dict(self.x["events"][0], changes),
                self.assertRaises(ValueError),
            ):
                self.inspect()

    def test_mapping_and_time(self):
        for changes in [
            {"mapping": self.ref("mapping1")},
            {"position": 0},
            {"site": "different"},
            {"stop_hour": 26},
            {"carrier_type": "module"},
        ]:
            with (
                patch.dict(self.x["roster"][3], changes),
                self.assertRaises(ValueError),
            ):
                self.inspect()
        with patch.dict(self.x, as_of_hour=22), self.assertRaises(ValueError):
            self.inspect()
        (self.root / "trace").write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            self.inspect()


class CalchasTests(unittest.TestCase):
    def test_event_time_and_censoring(self):
        from v13.field_trial import windows

        ce = (1, 2, 3, 4, 5, "CE")
        bad = (1, 2, 3, 4, 5, "UER")
        rows = list(windows({0: [ce], 10: [bad], 11: [bad], 13: [ce], 30: [ce]}, 10))
        self.assertEqual(
            [(r[0], r[2], r[3]) for r in rows],
            [(0, 10, 1), (11, 30, 0), (30, None, None)],
        )
        self.assertEqual(rows[1][1][6:], [0, 0, 1, 1, 1, 1, 1])
        self.assertEqual(rows[0][1][:3], [1, 0, 0])

    def test_public_export_preserves_original_request_id(self):
        from v13.field_lock import ORIGINAL, PUBLIC, receipt_plan
        from v13.field_trial import LOCK, plan

        self.assertEqual(read(LOCK), plan())
        self.assertEqual(digest(LOCK), PUBLIC)
        self.assertTrue(all(not Path(key).is_absolute() for key in plan()["sources"]))
        self.assertEqual(receipt_plan(LOCK), ORIGINAL)
        with tempfile.TemporaryDirectory() as tmp:
            q = Path(tmp) / "changed.json"
            q.write_bytes(encode(plan() | {"horizon": 1}))
            self.assertNotEqual(receipt_plan(q), ORIGINAL)

    def test_site_and_late_evidence(self):
        from v13.field_trial import DAY, inputs

        t = DAY * 3
        rows = [
            (1, ("site1",), [0], t, 0),
            (2, ("site2",), [1], t - 1, 1),
            (3, ("site3",), [2], t - 1, 1),
            (t, ("site3",), [3], None, None),
        ]
        self.assertEqual(inputs(rows)[-1], {"now": [3], "train": [[[1], 1]]})

    def test_shared_missing_label_cannot_independently_favor_both(self):
        from v13.strata import contrast

        cases = [(0, (0,), [], 1, 0), (2, (1,), [], None, None)]
        self.assertEqual(
            contrast(cases, [0, 0.9], [0, 0.9])["all_windows_bounds"], [0, 0]
        )
        self.assertEqual(
            contrast(cases, [0, 0.9], [0, 0.1])["all_windows_bounds"], [-0.4, 0.4]
        )

    def test_nested_loss_not_pooled_and_no_imputed_zero(self):
        from v13.field_trial import score

        cases = [
            (0, (0, 0), [], 1, 0),
            (2, (0, 0), [], 3, 0),
            (0, (0, 1), [], 1, 0),
            (0, (1, 0), [], 1, 1),
            (0, (2, 0), [], None, None),
        ]
        d = score(cases, [0] * 5)
        self.assertEqual((d["brier"], d["pooled_brier"]), (0.5, 0.25))
        self.assertEqual(d["completion_bounds"], [0.3333333, 0.6666667])
        self.assertIsNone(score(cases, [0] * 4 + [True]))
        self.assertIsNone(score(cases, [0] * 4 + [float("nan")]))


if __name__ == "__main__":
    unittest.main()

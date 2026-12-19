"""Offline field audit; anonymous fixtures are constructed under a temporary root only."""

import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import encode, read, sha
from v16 import field
from v16 import field_control as ctl


class Public(unittest.TestCase):
    def test_tied_capacity(self):
        rows = [(3, 1), (3, 0), (1, 1), (1, 0)]
        x = field.screening(rows * 5)
        self.assertEqual(x, field.screening(rows[::-1] * 5))
        self.assertEqual(x["ap"], 0.5)
        s = x["review_percent"]["5"]
        self.assertEqual((s["expected_tp"], s["tp_range"]), (0.5, [0, 1]))
        self.assertIsNone(field.screening([(1, 0)])["ap"])

    def test_nonfinite(self):
        for row in [(True, 1), (float("inf"), 1), (1, True), (1, -1)]:
            with self.assertRaises(ValueError):
                field.screening([row])

    def test_trigger_boundaries(self):
        d = field.DAY
        w = list(field.triggers({0, d, d + 1, d * 2 + 2}, {d}))
        self.assertEqual(
            w,
            [
                (0, 1, False, False, d),
                (d + 1, 0, False, True, None),
                (2 * d + 2, None, False, True, None),
            ],
        )
        self.assertEqual(list(field.triggers({0}, {0})), [(0, None, True, True, None)])

    def test_separate_recurrence(self):
        self.assertEqual(field.verify()["X46_prior_window_first_UER"], 2)
        x = read(field.RESULT)
        x["X46"]["strata"]["no_uer_through_decision"]["positive"] += 1
        with self.assertRaises(ValueError):
            field.audit_summary(x)

    def test_misreported_budget(self):
        x = read(field.RESULT)
        x["X55"]["subsets"]["original"]["rules"]["events_31d"]["review_percent"]["5"][
            "recall"
        ] = 1
        with self.assertRaises(ValueError):
            field.audit_summary(x)


class Controlled(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.keys = [Ed25519PrivateKey.generate() for _ in range(2)]
        self.pubs = [k.public_key().public_bytes_raw().hex() for k in self.keys]
        self.plan = {
            "schema": "dram-incident-v16",
            "scope": "internal-review",
            "track": "same-site",
            "decision_hour": 100,
            "horizon_hours": 24,
            "trained_through": 95,
            "unexposed": True,
            "rights_confirmed": True,
            "full_roster": True,
            "rights": self.store("rights", {"test": "rights"}),
            "protocol": self.store("protocol", {"test": "protocol"}),
            "roster": [],
            "decisions": [],
        }
        self.outcomes = {"as_of_hour": 160, "followup": [], "cases": []}
        for i in range(5):
            dev = i == 0
            prefix = str(i)
            row = {
                "die": "d" + prefix,
                "lot": "l" + prefix,
                "wafer": "w" + prefix,
                "carrier": "c" + prefix,
                "position": 0,
                "part": "P",
                "family": "DDR5",
                "site": "S",
                "design": "V",
                "recipe": "R",
                "start_hour": 0,
                "split": "dev" if dev else "test",
                "carrier_type": "module",
                "prior_failure": False,
            }
            self.plan["roster"].append(row)
            self.outcomes["followup"].append(
                {
                    "die": row["die"],
                    "stop_hour": 90 if dev else (124 if i == 3 else 145),
                }
            )
            if not dev:
                snap = {"die": row["die"], "feature_end": 99, "features": [i, 0.125]}
                self.plan["decisions"].append(
                    {
                        "die": row["die"],
                        "release": i != 2,
                        "snapshot": self.store("snap" + prefix, snap),
                    }
                )
        self.add_case(
            "mother",
            "root1",
            [
                ("d1", "CP", 101, "failure", False),
                ("d1", "FT", 104, "failure", True),
                ("d2", "CP", 102, "failure", True),
            ],
        )
        self.save()

    def store(self, name, data):
        payload = encode(data)
        (self.root / name).write_bytes(payload)
        return {"file": name, "sha256": sha(payload)}

    def add_case(self, name, exposure, rows):
        observations = [{"die": d, "step": s, "hour": t} for d, s, t, y, c in rows]
        ticket = {"parent": name, "observations": observations}
        ref = self.store(name + ".ticket", ticket)
        closure = {
            "parent": name,
            "ticket_sha256": ref["sha256"],
            "resolved": max(r[2] for r in rows) + 1,
            "exposure": exposure,
            "findings": [
                {**z, "truth": y, "critical": c}
                for z, (_, _, _, y, c) in zip(observations, rows, strict=True)
            ],
        }
        closure["source"] = self.store(name + ".raw", closure)
        self.outcomes["cases"].append(
            {
                "ticket": ref,
                "closure": self.store(name + ".closure", closure),
                "projection": deepcopy(closure),
            }
        )

    def save(self, resign=True):
        self.plan["roster_source"] = self.store("roster", self.plan["roster"])
        self.p = self.store("plan.json", self.plan)["sha256"]
        self.outcomes["plan_sha256"] = self.p
        self.outcomes["followup_source"] = self.store(
            "followup", self.outcomes["followup"]
        )
        self.a = self.store("adjudication.json", self.outcomes)["sha256"]
        if resign:
            sig = {
                r: k.sign(ctl.message(r, self.p, self.a)).hex()
                for r, k in zip(("QA", "FA"), self.keys, strict=True)
            }
            self.store("review.json", sig)

    def run_audit(self):
        return ctl.audit(self.root, self.p, self.a, *self.pubs)

    def reject(self):
        self.save()
        with self.assertRaises(ValueError):
            self.run_audit()

    def test_multiple_members_retests_and_no_ticket(self):
        summary = self.run_audit()
        self.assertFalse(summary["rankable"])
        self.assertEqual(summary["enterprise"], "pending")
        self.assertNotIn("mother", str(summary))
        self.assertEqual(summary["linked_test_dies"], 2)
        self.assertEqual(summary["test_dies"], 4)
        self.assertEqual(summary["test_parent_cases"], 1)
        self.assertEqual(summary["test_lineage_components"], 3)
        self.assertEqual(summary["critical_escaped_parents"], 1)
        z = summary["products"]["DDR5"]
        self.assertEqual(
            (z["failed_dies"], z["missed_dies"], z["released"], z["unknown_released"]),
            (2, 1, 3, 1),
        )
        self.assertEqual(len(z["leave_component_out"]), 3)
        self.assertEqual(z["risk_interval"], [0.33333333, 0.66666667])

    def test_disagreement_after_new_outer_digest_and_reviews(self):
        self.outcomes["cases"][0]["projection"]["findings"][1].update(
            truth="clear", critical=False
        )
        self.reject()

    def test_bad_external_review(self):
        self.plan["decisions"][0]["release"] = False
        self.save(resign=False)
        with self.assertRaises(ValueError):
            self.run_audit()

    def test_repeated_reviewer_key(self):
        self.pubs[1] = self.pubs[0]
        with self.assertRaises(ValueError):
            self.run_audit()

    def test_time_and_alias_leakage(self):
        self.add_case("other", "ROOT1", [("d0", "FT", 65, "clear", False)])
        self.reject()

    def test_same_lot_alias(self):
        self.plan["roster"][2]["lot"] = " Ｌ０ "
        self.reject()

    def test_split_confounded(self):
        self.plan["roster"][2]["site"] = "another"
        self.reject()

    def test_hidden_outcome_in_input(self):
        self.plan["decisions"][0]["snapshot"] = self.store(
            "snap1",
            {"die": "d1", "feature_end": 99, "features": [0], "truth": "failure"},
        )
        self.reject()

    def test_omitted_no_ticket(self):
        self.plan["decisions"].pop()
        self.reject()

    def test_already_failed(self):
        self.add_case("first", "root2", [("d4", "FT", 100, "failure", True)])
        self.reject()

    def test_tampered_closure_evidence(self):
        (self.root / "mother.raw").write_text("new")
        with self.assertRaises(ValueError):
            self.run_audit()

    def test_conflicting_decisions(self):
        self.plan["decisions"].append(self.plan["decisions"][0])
        self.reject()

    def test_new_site(self):
        self.plan["track"] = "new-site"
        self.reject()
        self.plan["roster"][0]["site"] = "s2"
        self.save()
        self.assertEqual(self.run_audit()["track"], "new-site")

    def test_product(self):
        self.plan["track"] = "held-product"
        self.reject()
        self.plan["roster"][0].update(
            family="HBM3", design="new", part="Q", carrier_type="stack"
        )
        self.plan["roster"].append(
            dict(
                self.plan["roster"][0],
                family="HBM4",
                die="Z",
                carrier="c9",
                wafer="w9",
                lot="l9",
                part="QQ",
                design="alt",
            )
        )
        self.outcomes["followup"].append({"die": "Z", "stop_hour": 95})
        self.save()
        self.assertEqual(self.run_audit()["track"], "held-product")

    def test_different_parents_same_exposure(self):
        self.add_case("sibling", "ROOT1", [("d3", "FT", 120, "failure", False)])
        self.save()
        run = self.run_audit()
        self.assertEqual(run["test_lineage_components"], 2)
        self.assertEqual(run["test_parent_cases"], 2)

    def test_unknown(self):
        self.add_case("new", "exposure2", [("d4", "FT", 115, "unknown", False)])
        self.save()
        self.assertEqual(self.run_audit()["products"]["DDR5"]["unknown_released"], 2)

    def test_forged_verdict_and_projection_with_original_unchanged(self):
        case = self.outcomes["cases"][0]
        case["projection"]["findings"][1]["critical"] = False
        case["closure"] = self.store("mother.closure", case["projection"])
        self.reject()

    def test_unknown_releases_are_not_zero(self):
        z = self.run_audit()["products"]["DDR5"]
        self.assertIsNone(z["max_lot_upper_if_all_release"])
        self.assertEqual(z["min_lots_per_profile"], 4)
        for split in ("lot", "component", "site"):
            for row in z["leave_" + split + "_out"]:
                for k in ["n", "failed_dies", "missed_dies", "released"]:
                    self.assertEqual(z[k], row[split][k] + row["complement"][k])

    def test_no_releases(self):
        for d in self.plan["decisions"]:
            d["release"] = False
        self.save()
        self.assertEqual(
            self.run_audit()["products"]["DDR5"]["risk_interval"], [None, None]
        )

    def test_synthetic_split_independent_of_ticket_presence(self):
        self.outcomes["cases"] = []
        self.save()
        z = self.run_audit()
        self.assertEqual(z["linked_test_dies"], 0)
        self.assertEqual(z["test_dies"], 4)
        self.assertIsNone(z["products"]["DDR5"]["miss_fraction_observed"])

    def test_bad_carrier_placement(self):
        self.plan["roster"][2]["carrier"] = "C1"
        self.reject()

    def test_same_carrier_different_dies(self):
        self.plan["roster"][3].update(carrier="C4", position=1)
        self.save()
        self.assertEqual(self.run_audit()["test_lineage_components"], 2)

    def test_release_past_horizon_cannot_make_failure(self):
        self.add_case("later", "root3", [("d4", "FT", 125, "failure", True)])
        self.save()
        self.assertEqual(self.run_audit()["products"]["DDR5"]["failed_dies"], 2)

    def test_at_horizon_is_included(self):
        self.add_case("later", "root3", [("d4", "FT", 124, "failure", True)])
        self.save()
        self.assertEqual(self.run_audit()["products"]["DDR5"]["failed_dies"], 3)

    def test_late_feature(self):
        self.plan["decisions"][0]["snapshot"] = self.store(
            "snap1", {"die": "d1", "feature_end": 101, "features": [0]}
        )
        self.reject()

    def history(self):
        ref = self.outcomes["cases"][0]["ticket"]["sha256"]
        history = []
        for row in self.outcomes["followup"][1:]:
            d = row["die"]
            row.update(
                complete=True,
                replaced=False,
                tickets=[ref] if d in ("d1", "d2") else [],
            )
            history.append(
                {
                    "die": d,
                    "from_hour": 0,
                    "through_hour": 100,
                    "continuous": True,
                    "replaced": False,
                    "observations": [],
                }
            )
        history[1]["observations"] = [
            {
                "hour": 35,
                "known_at": 50,
                "truth": "failure",
                "parent": "old",
                "exposure": "oldbatch",
            }
        ]
        self.plan["roster"][2]["prior_failure"] = True
        self.plan["history_source"] = self.store("history", history)
        return history

    def test_legacy_is_not_first(self):
        result = self.run_audit()
        self.assertFalse(result["history_and_followup_linked"])
        d = result["products"]["DDR5"]["baseline_strata"]
        self.assertEqual(
            (d["first_risk"]["n"], d["recurrence"]["n"], d["history_unknown"]["n"]),
            (0, 0, 4),
        )

    def test_new_and_recurrent(self):
        self.history()
        self.save()
        result = self.run_audit()
        self.assertTrue(result["history_and_followup_linked"])
        d = result["products"]["DDR5"]["baseline_strata"]
        self.assertEqual(
            (d["first_risk"]["n"], d["recurrence"]["n"], d["history_unknown"]["n"]),
            (3, 1, 0),
        )
        self.assertEqual(d["first_risk"]["failed_dies"], 1)
        self.assertEqual(d["first_risk"]["missed_dies"], 1)
        self.assertEqual(d["recurrence"]["failed_dies"], 1)
        self.assertEqual(d["recurrence"]["missed_dies"], 0)

    def test_unknown_replacement_and_history_gap(self):
        prior = self.history()
        prior[0]["continuous"] = False
        prior[1]["replaced"] = True
        prior[2]["observations"] = [
            {
                "hour": 30,
                "known_at": 30,
                "truth": "unknown",
                "parent": "missing",
                "exposure": "bad",
            }
        ]
        prior[3]["through_hour"] = 99
        self.plan["history_source"] = self.store("history", prior)
        self.save()
        d = self.run_audit()["products"]["DDR5"]["baseline_strata"]
        self.assertEqual(d["history_unknown"]["n"], 4)
        self.assertEqual(d["first_risk"]["n"], 0)
        self.assertIsNone(d["first_risk"]["risk_interval"][0])

    def test_followup_list_missing_case(self):
        self.history()
        self.outcomes["cases"] = []
        self.reject()

    def test_followup_coverage_gap(self):
        self.history()
        self.outcomes["followup"][4]["complete"] = False
        self.save()
        z = self.run_audit()["products"]["DDR5"]
        self.assertEqual(z["unknown_released"], 2)
        self.assertEqual(z["risk_interval"], [0.33333333, 1])

    def test_replaced_followup(self):
        self.history()
        self.outcomes["followup"][4]["replaced"] = True
        self.save()
        self.assertEqual(self.run_audit()["products"]["DDR5"]["unknown_released"], 2)

    def test_no_prior_flag_forgery(self):
        self.history()
        self.plan["roster"][2]["prior_failure"] = False
        self.reject()

    def test_disallow_postdecisional_label(self):
        prior = self.history()
        prior[1]["observations"][0]["known_at"] = 101
        self.plan["history_source"] = self.store("history", prior)
        self.reject()

    def test_suppressed_history_record(self):
        prior = self.history()
        self.plan["history_source"] = self.store("history", prior[:-1])
        self.reject()

    def test_hist_raw_changed(self):
        self.history()
        self.save()
        (self.root / "history").write_text("[]")
        with self.assertRaises(ValueError):
            self.run_audit()

    def test_reopened_case_cannot_count_again(self):
        prior = self.history()
        prior[1]["observations"][0]["parent"] = "MOTHER"
        self.plan["history_source"] = self.store("history", prior)
        self.reject()

    def test_single_cluster_multiple_lots(self):
        self.add_case(
            "merged",
            "root1",
            [("d3", "FT", 105, "clear", False), ("d4", "FT", 109, "clear", False)],
        )
        self.save()
        z = self.run_audit()["products"]["DDR5"]
        self.assertEqual(
            (z["min_lots_per_profile"], z["min_components_per_profile"]), (4, 1)
        )
        self.assertFalse(z["multiple_disjoint_components_per_profile"])

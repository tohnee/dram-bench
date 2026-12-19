"""Temporary generated data only. No enterprise scores or human testimony."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_v17_cohort import Cut, token
from v11.core import encode, sha
from v17 import cohort
from v18 import arms


def public(k):
    return k.public_key().public_bytes_raw().hex()


class Trial:
    def __init__(self, root, i=0, track="same-site", product="DDR5"):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        self.c = Cut(root, i, track, product)
        self.qa = [Ed25519PrivateKey.generate() for _ in range(2)]
        self.keys = {role: Ed25519PrivateKey.generate() for role in arms.ROLES}
        self.credentials = {
            role: {
                "role": role,
                "principal": token("operator-" + role),
                "key": public(key),
                "qualification": "senior_engineer"
                if role in arms.HUMANS
                else ("deployed_rule" if role == "current_rule" else "frozen_model"),
                "valid_from": 0,
                "valid_until": self.c.t + 1,
                "original": self.c.store(
                    "arms-enrolled/original-" + role, "synthetic-" + role
                ),
            }
            for role, key in self.keys.items()
        }
        self.c.actions["d0"] = False
        self.tariff = {
            "unit": "review_seconds",
            "budgets": {product: 60},
            "roster": [
                {
                    "die": f"d{k}",
                    "alias": token(f"{i}-hidden-{k}"),
                    "seconds": 30 if k < 2 else 60,
                }
                for k in range(4)
            ],
        }
        self.held = {
            "current_rule": {0, 1},
            "model": {3},
            "senior": {2},
            "assisted": {0, 1},
        }
        self.payloads = {}
        self.maximum = 500_000
        self.min_hours = 1
        self.monitor_changes = {}

    def enroll(self):
        c = self.c
        slot = c.enroll()
        self.lock = json.loads((c.root / "enrollment.json").read_bytes())
        self.lock["hold_ppm"] = self.maximum
        slot["enrollment_sha256"] = c.e = c.store("enrollment.json", self.lock)[
            "sha256"
        ]
        slot["products"] = sorted(self.tariff["budgets"])
        self.book = {
            "schema": cohort.SCHEMA,
            "namespace": token("demo"),
            "slots": [slot],
            "exposed": [],
            "closed": [],
        }
        c.b = c.store("ledger.json", self.book)["sha256"]
        self.p = {
            "schema": arms.SCHEMA,
            "ledger_sha256": c.b,
            "shadow_only": True,
            "input_hour": c.t - 1,
            "min_lead_hours": self.min_hours,
            "review_source": c.store("arms-enrolled/rates", self.tariff),
            "credentials": {
                r: c.store("arms-enrolled/" + r, self.credentials[r])
                for r in arms.ROLES
            },
            "max_human_seconds": 120,
            "max_model_tokens": 1000,
        }
        self.pp = c.store("arms-plan.json", self.p)["sha256"]
        return c.root, c.b, self.pp

    def decide(self):
        c = self.c
        c.decide(self.book)
        features = {r["die"]: r["features"] for r in c.features}
        families = {u["die"]: u["family"] for u in c.units}
        prices = {
            r["alias"]: (
                r["die"],
                families[r["die"]],
                r["seconds"],
            )
            for r in self.tariff["roster"]
        }
        self.packet = arms.packets(
            self.lock, self.p, features, prices, self.tariff["budgets"]
        )
        for role in arms.ROLES:
            start = 3600 * (c.t - 1) + (121 if role == "assisted" else 0)
            self.payloads[role] = {
                "schema": arms.SCHEMA,
                "role": role,
                "protocol_sha256": self.pp,
                "input_sha256": sha(encode(self.packet)),
                "advice_sha256": None,
                "start_second": start,
                "finish_second": start + 120,
                "human_seconds": 100 if role in arms.HUMANS else 0,
                "model_tokens": 800 if role == "model" else 0,
                "session": token("session-" + role),
                "actions": [
                    {"alias": r["alias"], "release": i not in self.held[role]}
                    for i, r in enumerate(self.tariff["roster"])
                ],
            }

    def lock_actions(self, corrupt_usage=False):
        c = self.c
        batch = {
            "schema": arms.SCHEMA,
            "decision_sha256": c.s,
            "protocol_sha256": self.pp,
            "receipts": {},
        }
        for role, z in self.payloads.items():
            if (
                role == "assisted"
                and z["advice_sha256"] is None
                and "model" in batch["receipts"]
            ):
                z["advice_sha256"] = batch["receipts"]["model"]["sha256"]
            u = {
                k: z[k]
                for k in (
                    "role",
                    "input_sha256",
                    "advice_sha256",
                    "session",
                    "start_second",
                    "finish_second",
                    "human_seconds",
                    "model_tokens",
                )
            }
            u.update(
                principal=self.credentials[role]["principal"],
                review_seconds=self.tariff["budgets"],
                actions_sha256=sha(encode(z["actions"])),
            )
            if corrupt_usage:
                u["finish_second"] -= 1
            z["usage_source"] = c.store("arms-decided/log-" + role, u)
            batch["receipts"][role] = c.store(
                "arms-decided/" + role,
                {"payload": z, "signature": self.keys[role].sign(encode(z)).hex()},
            )
        self.bp = c.store("arms-bundle.json", batch)["sha256"]
        return c.root, c.b, self.pp, c.s, self.bp

    def close(self):
        c = self.c
        c.resolve(self.qa)
        surveillance = {
            "protocol_sha256": c.frame["protocol"]["sha256"],
            "followup_sha256": sha(encode(c.followup)),
            "concealed_until_hour": c.t + 40,
            "no_trial_intervention": True,
            "uniform_followup": True,
            "reviewers": {"QA": token("QA"), "FA": token("FA")},
            "original": c.store("arms-outcome/log", "synthetic-followup"),
            **self.monitor_changes,
        }
        proof = c.store("arms-outcome/proof", surveillance)
        c.store(
            "arms-review.json",
            {
                "surveillance": proof,
                **{
                    r: k.sign(
                        encode(arms.approval(r, self.bp, c.a, proof["sha256"]))
                    ).hex()
                    for r, k in zip(("QA", "FA"), self.qa, strict=True)
                },
            },
        )
        return c.root, c.b, self.pp, c.s, self.bp, c.a, *map(public, self.qa)


class Shadow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a = Trial(self.root)

    def run_cut(self, a):
        a.enroll()
        a.decide()
        a.lock_actions()
        return arms.audit(*a.close())

    def test_empty_public(self):
        r = arms.status()
        self.assertIsNone(r["scores"])
        self.assertEqual(len(r["arms"]), 4)
        self.assertEqual(list(r["arms"].values()), [None] * 4)
        self.assertEqual(
            [v for row in r["matrix"].values() for v in row.values()], [None] * 9
        )

    def test_preflight_has_no_outcome_or_hidden_identity(self):
        a = self.a
        self.assertEqual(arms.preflight(*a.enroll())["stage"], "enrollment")
        self.assertFalse((a.c.root / "decision.json").exists())
        a.decide()
        self.assertIsNone(arms.preflight(*a.lock_actions())["scores"])
        self.assertFalse((a.c.root / "adjudication.json").exists())
        self.assertEqual(
            set(a.packet["cases"][0]), {"alias", "family", "seconds", "values"}
        )
        self.assertNotIn('"d0"', json.dumps(a.packet))

    def test_paired_weighted_review_and_misses(self):
        r = self.run_cut(self.a)
        self.assertFalse(r["rankable"])
        self.assertEqual(r["enterprise"], "pending")
        self.assertEqual(r["unique_components"], 3)
        self.assertNotIn(self.a.c.event["parent"], str(r))
        self.assertNotIn(self.a.credentials["senior"]["principal"], str(r))
        self.assertEqual(
            [set(row["review_seconds"].values()) for row in r["usage"].values()],
            [{60}] * 4,
        )
        self.assertEqual(r["usage"]["assisted"]["triage_seconds"], 241)
        self.assertEqual(r["usage"]["assisted"]["model_tokens"], 800)
        p = r["products"]["DDR5"]
        senior = p["arms"]["senior"]
        current = p["arms"]["current_rule"]
        self.assertEqual(current["dies"]["held"], 2)
        self.assertEqual(senior["dies"]["held"], 1)
        self.assertEqual(senior["dies"]["critical_escaped"], 1)
        self.assertEqual(senior["dies"]["missed_dies"], 2)
        self.assertEqual(senior["dies"]["risk_interval"], [0.66666667] * 2)
        self.assertEqual(senior["components"]["escape_sensitivity"], [0.5, 0.5])
        self.assertEqual(senior["components"]["failed"], 1)
        self.assertEqual(senior["components"]["missed"], 1)
        self.assertEqual(senior["components"]["mean_lead_hours_misses_zero"], 0)
        self.assertIsNone(senior["components"]["median_detected_lead_hours"])
        self.assertEqual(current["components"]["median_detected_lead_hours"], 1)
        self.assertEqual(current["components"]["timely_fraction"], 1)
        vs = p["paired_components"]
        self.assertEqual(len(vs), 6)
        self.assertEqual(vs[0]["missed_right_only"], 1)
        self.assertEqual(vs[0]["timely_left_only"], 1)
        self.assertEqual(
            p["history_strata"]["recurrence"]["arms"]["current_rule"]["components"][
                "median_detected_lead_hours"
            ],
            3,
        )

    def test_tracks(self):
        for i, (track, product) in enumerate(
            zip(cohort.TRACKS, cohort.FAMILIES, strict=True), 1
        ):
            r = self.run_cut(Trial(self.root, i, track, product))
            self.assertEqual(r["track"], track)
            self.assertEqual(list(r["products"]), [product])

    def test_incomplete_right_censored(self):
        self.a.c.followup[2]["complete"] = False
        self.a.c.followup[3]["stop_hour"] = self.a.c.t + 24
        p = self.run_cut(self.a)["products"]["DDR5"]["arms"]["current_rule"]
        self.assertEqual(p["dies"]["unknown_released"], 2)
        self.assertEqual(p["components"]["escape_sensitivity"], [0, 1])
        self.assertEqual(p["components"]["miss_sensitivity"], [0, 0.66666667])

    def test_not_timely(self):
        self.a.min_hours = 2
        p = self.run_cut(self.a)["products"]["DDR5"]["arms"]["current_rule"]
        self.assertEqual(p["components"]["timely"], 0)
        self.assertEqual(p["components"]["missed"], 0)

    def test_no_truth_denominator(self):
        for r in self.a.c.event["findings"]:
            r.update(truth="clear", critical=False)
        p = self.run_cut(self.a)["products"]["DDR5"]["arms"]["assisted"]
        self.assertIsNone(p["components"]["observed_miss_fraction"])
        self.assertIsNone(p["components"]["timely_fraction"])

    def test_slot_laundering(self):
        self.a.tariff["roster"][2]["seconds"] = 59
        self.a.enroll()
        self.a.decide()
        with self.assertRaises(ValueError):
            arms.preflight(*self.a.lock_actions())

    def test_rule_binding(self):
        self.a.held["current_rule"] = {2}
        self.a.enroll()
        self.a.decide()
        with self.assertRaises(ValueError):
            arms.preflight(*self.a.lock_actions())

    def test_hold_limit(self):
        self.a.maximum = 400000
        self.a.enroll()
        self.a.decide()
        with self.assertRaises(ValueError):
            arms.preflight(*self.a.lock_actions())

    def test_equal_credits_required(self):
        for i, selection in enumerate((set(), {0}, {0, 1, 3}), 1):
            a = Trial(self.root, i)
            a.held["senior"] = selection
            a.enroll()
            a.decide()
            with self.assertRaises(ValueError):
                arms.preflight(*a.lock_actions())

    def test_credentials(self):
        for i, updates in enumerate(
            (
                {"principal": token("operator-senior")},
                {"qualification": "junior"},
                {"key": public(self.a.keys["model"])},
                {"valid_until": 100},
            )
        ):
            a = self.a
            a.credentials["assisted"].update(updates)
            with self.subTest(i=i), self.assertRaises(ValueError):
                arms.preflight(*a.enroll())
            a.credentials["assisted"].update(
                principal=token("operator-assisted"),
                key=public(a.keys["assisted"]),
                qualification="senior_engineer",
                valid_until=101,
            )

    def test_unknown_or_exposed_alias(self):
        self.a.tariff["roster"][1]["alias"] = self.a.c.ids[0]["keys"]["carrier"]
        with self.assertRaises(ValueError):
            arms.preflight(*self.a.enroll())

    def test_feature_known_after_packet(self):
        self.a.c.features[0]["known_at"] = self.a.c.t
        self.a.enroll()
        self.a.decide()
        with self.assertRaises(ValueError):
            arms.preflight(*self.a.lock_actions())

    def test_bad_signed_records(self):
        cases = [
            ("model", "session", token("session-senior")),
            ("senior", "advice_sha256", token("advice")),
            ("assisted", "advice_sha256", token("other-advice")),
            ("assisted", "start_second", (self.a.c.t - 1) * 3600 + 119),
            ("assisted", "model_tokens", 1),
            ("model", "model_tokens", 1001),
            ("model", "input_sha256", token("other-input")),
            ("model", "finish_second", self.a.c.t * 3600 + 1),
            ("senior", "start_second", (self.a.c.t - 1) * 3600 - 1),
            ("senior", "human_seconds", 0),
            ("senior", "human_seconds", 121),
        ]
        a = self.a
        a.enroll()
        for role, k, value in cases:
            a.decide()
            a.payloads[role][k] = value
            with self.subTest(role=role, key=k), self.assertRaises(ValueError):
                arms.preflight(*a.lock_actions())

    def test_missing_response_or_duplicated_decision(self):
        a = self.a
        a.enroll()
        a.decide()
        del a.payloads["senior"]
        with self.assertRaises(ValueError):
            arms.preflight(*a.lock_actions())
        for n in range(3):
            a.decide()
            rows = a.payloads["senior"]["actions"]
            if n == 0:
                rows.pop()
            elif n == 1:
                rows[1] = rows[0]
            else:
                rows[2]["release"] = 0
            with self.assertRaises(ValueError):
                arms.preflight(*a.lock_actions())

    def test_usage_disagrees(self):
        self.a.enroll()
        self.a.decide()
        with self.assertRaises(ValueError):
            arms.preflight(*self.a.lock_actions(True))

    def test_actor_signed_by_other_key(self):
        a = self.a
        a.enroll()
        a.decide()
        a.keys["senior"] = a.keys["model"]
        with self.assertRaises(ValueError):
            arms.preflight(*a.lock_actions())

    def test_external_reviewer_cannot_be_actor(self):
        a = self.a
        a.enroll()
        a.decide()
        a.lock_actions()
        a.qa[0] = a.keys["senior"]
        with self.assertRaises(ValueError):
            arms.audit(*a.close())

    def test_both_signature_sets_required(self):
        self.run_cut(self.a)
        for filename in ("arms-review.json", "series-review.json"):
            args = self.a.close()
            self.a.c.store(filename, {"QA": "a" * 128, "FA": "b" * 128})
            with self.assertRaises(ValueError):
                arms.audit(*args)

    def test_no_hidden_decisions_needed_for_blind_packet(self):
        a = self.a
        args = a.enroll()
        ref = a.c.store("decision/features", a.c.features)
        packet = arms.project(*args, ref)
        self.assertFalse((a.c.root / "plan.json").exists())
        self.assertFalse((a.c.root / "arms-bundle.json").exists())
        a.decide()
        self.assertEqual(packet, a.packet)
        for rows in (
            a.c.features[:-1],
            a.c.features + [a.c.features[0]],
            [dict(r, truth="failure") for r in a.c.features],
        ):
            malformed = a.c.store("decision/features", rows)
            with self.assertRaises(ValueError):
                arms.project(*args, malformed)

    def test_disclosure_or_selection_rejected(self):
        a = self.a
        a.enroll()
        a.decide()
        a.lock_actions()
        for change in [
            {"concealed_until_hour": a.c.t + 39},
            {"uniform_followup": False},
            {"no_trial_intervention": False},
            {"followup_sha256": token("partial")},
            {"protocol_sha256": token("other")},
            {"reviewers": {"QA": token("operator-model"), "FA": token("FA")}},
        ]:
            a.monitor_changes = change
            with self.subTest(case=change), self.assertRaises(ValueError):
                arms.audit(*a.close())

    def test_two_products_cannot_exchange_unused_budget(self):
        a = self.a
        b = Cut(self.root, 1, "same-site", "HBM3")
        # Align enrollment clocks and keep disjoint physical identifiers.
        for r in b.units:
            for k in ("wafer", "carrier", "lot"):
                r[k] = "other-" + r[k]
            r["start_hour"] = 0
        for rows in (b.dev, b.history, b.features, b.followup):
            for r in rows:
                for k in (
                    "from_hour",
                    "through_hour",
                    "feature_end",
                    "known_at",
                    "stop_hour",
                ):
                    if k in r:
                        r[k] -= b.origin
                for row in r.get("observations", []):
                    row["hour"] -= b.origin
                    row["known_at"] -= b.origin
        for name in ("units", "ids", "dev", "history", "features", "followup"):
            for r in getattr(b, name):
                r["die"] = "h" + r["die"][1:]
                getattr(a.c, name).append(r)
        a.c.actions.update({f"h{k}": k >= 2 for k in range(4)})
        a.tariff["roster"].extend(
            [
                {
                    "die": f"h{k}",
                    "alias": token(f"h{k}"),
                    "seconds": 30 if k < 2 else 60,
                }
                for k in range(4)
            ]
        )
        a.tariff["budgets"]["HBM3"] = 60
        for held in a.held.values():
            held.update({4, 5})
        r = self.run_cut(a)
        self.assertEqual(set(r["products"]), {"DDR5", "HBM3"})
        # Still exactly 120 seconds in total, allocated only to HBM3 instead.
        a.held["model"] = {6, 7}
        a.decide()
        with self.assertRaises(ValueError):
            arms.preflight(*a.lock_actions())

    def test_held_healthy_sibling_does_not_rescue_a_failure(self):
        members = {"a", "b", "c"}
        labels = {"a": True, "b": False, "c": None}
        groups = {"a": 0, "b": 0, "c": 0}
        decisions = {"a": True, "b": False, "c": False}
        r, missed, _ = arms.score_arm(
            members, decisions, groups, labels, {"a": 6}, set(), 4
        )
        self.assertEqual(missed, {0})
        self.assertEqual(r["components"]["escape_sensitivity"], [1, 1])
        decisions = {"a": False, "b": True, "c": True}
        r, missed, _ = arms.score_arm(
            members, decisions, groups, labels, {"a": 6}, set(), 4
        )
        self.assertEqual(missed, set())
        self.assertEqual(r["components"]["escape_sensitivity"], [0, 1])
        self.assertEqual(r["components"]["miss_sensitivity"], [0, 1])

    def test_temporal_window_and_repeat_deduplication(self):
        a = self.a
        a.c.event["resolved"] = a.c.t + 29
        a.c.event["findings"].extend(
            [
                {
                    "die": "d1",
                    "hour": a.c.t + 23,
                    "step": "FA",
                    "truth": "failure",
                    "critical": True,
                },
                {
                    "die": "d2",
                    "hour": a.c.t + 24,
                    "step": "FIELD",
                    "truth": "failure",
                    "critical": False,
                },
                {
                    "die": "d3",
                    "hour": a.c.t + 25,
                    "step": "FIELD",
                    "truth": "failure",
                    "critical": False,
                },
            ]
        )
        p = self.run_cut(a)["products"]["DDR5"]["arms"]["current_rule"]
        self.assertEqual(p["dies"]["failed_dies"], 3)
        self.assertEqual(p["dies"]["missed_dies"], 1)
        self.assertEqual(p["components"]["missed"], 1)
        self.assertEqual(p["components"]["failed"], 1)
        self.assertEqual(p["components"]["timely"], 0)

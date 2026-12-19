"""Generated, non-enterprise evidence. Never touch the repository's data or any network."""

import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import encode, sha
from v16 import field_control as ctl
from v17 import cohort as c


def token(x):
    return sha(x.encode())


class Cut:
    def __init__(self, root, index, track="same-site", product="DDR5"):
        self.root = root / str(index)
        self.root.mkdir()
        self.i = index
        self.track = track
        self.product = product
        self.origin = 200 * index
        self.t = self.origin + 100
        self.units = []
        self.ids = []
        self.dev = []
        self.history = []
        self.features = []
        self.followup = []
        self.actions = {}
        self.events = []
        self.source = {}
        families = ["DDR5", "HBM3", "HBM4"]
        train = (
            [p for p in families if p != product]
            if track == "held-product"
            else [product]
        )
        for n, p in enumerate([product] * 4 + train):
            d = "d" + str(n)
            test = n < 4
            site = "B" if not test and track == "new-site" else "A"
            row = {
                "die": d,
                "family": p,
                "part": "p" + p,
                "design": "design" + p,
                "site": site,
                "recipe": "R",
                "lot": "lot" + d,
                "carrier": "carrier" + d,
                "wafer": "w" + d,
                "position": 0,
                "carrier_type": "module" if p == "DDR5" else "stack",
                "split": "test" if test else "dev",
                "start_hour": self.origin,
                "prior_failure": n == 1,
            }
            self.units.append(row)
            self.ids.append(
                {"die": d, "keys": {k: token(str(index) + k + d) for k in c.PHYSICAL}}
            )
            if test:
                obs = (
                    []
                    if n != 1
                    else [
                        {
                            "hour": self.t - 50,
                            "known_at": self.t - 40,
                            "truth": "failure",
                            "parent": token(f"prior{index}"),
                            "exposure": token(f"prev{index}"),
                        }
                    ]
                )
                self.history.append(
                    {
                        "die": d,
                        "from_hour": self.origin,
                        "through_hour": self.t,
                        "continuous": True,
                        "replaced": False,
                        "observations": obs,
                    }
                )
                self.features.append(
                    {
                        "die": d,
                        "feature_end": self.t - 2,
                        "known_at": self.t - 1,
                        "features": [n, 42],
                    }
                )
                self.actions[d] = n != 1
                self.followup.append(
                    {
                        "die": d,
                        "stop_hour": self.t + 30,
                        "complete": True,
                        "replaced": False,
                        "tickets": [],
                    }
                )
            else:
                self.dev.append(
                    {
                        "die": d,
                        "stop_hour": self.t - 30,
                        "complete": True,
                        "observations": [
                            {
                                "hour": self.t - 50,
                                "known_at": self.t - 40,
                                "truth": "clear",
                                "parent": token(f"dev-{index}-{d}"),
                                "exposure": token(f"dev-exp-{index}-{d}"),
                            }
                        ],
                    }
                )
                self.followup.append({"die": d, "stop_hour": self.t - 30})
        self.event = {
            "parent": token(f"new{index}"),
            "exposure": token(f"new-exposure{index}"),
            "resolved": self.t + 5,
            "findings": [
                {
                    "die": "d0",
                    "hour": self.t + 1,
                    "step": "CP",
                    "truth": "failure",
                    "critical": True,
                },
                {
                    "die": "d1",
                    "hour": self.t + 3,
                    "step": "FT",
                    "truth": "failure",
                    "critical": False,
                },
            ],
        }

    def store(self, name, data):
        raw = encode(data)
        p = self.root / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(raw)
        return {"file": name, "sha256": sha(raw)}

    def enroll(self):
        self.frame = {
            "schema": "dram-incident-v16",
            "scope": "internal-review",
            "track": self.track,
            "decision_hour": self.t,
            "horizon_hours": 24,
            "trained_through": self.t - 10,
            "rights_confirmed": True,
            "full_roster": True,
            "unexposed": True,
            "rights": self.store("enrolled/rights", "synthetic"),
            "protocol": self.store("enrolled/protocol", "demo"),
            "roster": self.units,
            "roster_source": self.store("enrolled/roster", self.units),
        }
        lock = {
            "schema": c.SCHEMA,
            "namespace": token("demo"),
            "enrolled_hour": self.t - 5,
            "frame": self.frame,
            "columns": ["retest_count", "cells_tested"],
            "hold_ppm": 300000,
            "miss_ppm": 50000,
            "escape_ppm": 10000,
            "identities_source": self.store("enrolled/ids", self.ids),
            "development_source": self.store("enrolled/dev", self.dev),
        }
        self.e = self.store("enrollment.json", lock)["sha256"]
        groups = defaultdict(set)
        for r, z in zip(self.units, self.ids, strict=True):
            groups[r["split"]].update(z["keys"].values())
        return {
            "track": self.track,
            "products": [self.product],
            "enrolled_hour": self.t - 5,
            "decision_hour": self.t,
            "enrollment_sha256": self.e,
            "dev": sorted(groups["dev"]),
            "test": sorted(groups["test"]),
        }

    def decide(self, book):
        self.b = self.store("ledger.json", book)["sha256"]
        decisions = []
        for z in self.features:
            snap = {k: z[k] for k in ("die", "feature_end", "features")}
            d = z["die"]
            decisions.append(
                {
                    "die": d,
                    "release": self.actions[d],
                    "snapshot": self.store("decision/" + d, snap),
                }
            )
        plan = {
            **self.frame,
            "decisions": decisions,
            "history_source": self.store("decision/history", self.history),
        }
        self.p = self.store("plan.json", plan)["sha256"]
        decision = {
            "schema": c.SCHEMA,
            "ledger_sha256": self.b,
            "enrollment_sha256": self.e,
            "plan_sha256": self.p,
            "features_source": self.store("decision/features", self.features),
        }
        self.s = self.store("decision.json", decision)["sha256"]

    def resolve(self, keys):
        obs = [
            {k: f[k] for k in ("die", "hour", "step")} for f in self.event["findings"]
        ]
        ticket = self.store(
            "outcome/ticket", {"parent": self.event["parent"], "observations": obs}
        )
        closure = {**self.event, "ticket_sha256": ticket["sha256"]}
        closure["source"] = self.store("outcome/source", closure)
        case = {
            "ticket": ticket,
            "projection": closure,
            "closure": self.store("outcome/closure", closure),
        }
        for z in self.followup:
            if "tickets" in z:
                z["tickets"] = (
                    [ticket["sha256"]] if any(r["die"] == z["die"] for r in obs) else []
                )
        outcomes = {
            "plan_sha256": self.p,
            "as_of_hour": self.t + 40,
            "followup": self.followup,
            "followup_source": self.store("outcome/followup", self.followup),
            "cases": [case],
        }
        self.a = self.store("adjudication.json", outcomes)["sha256"]
        self.store(
            "series-review.json",
            {
                r: k.sign(ctl.message(r, self.s, self.a)).hex()
                for r, k in zip(("QA", "FA"), keys, strict=True)
            },
        )
        return (
            self.root,
            self.b,
            self.s,
            self.a,
            *(k.public_key().public_bytes_raw().hex() for k in keys),
        )


class Cohort(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        self.keys = [Ed25519PrivateKey.generate() for _ in range(2)]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a = Cut(self.root, 0)

    def series(self, *more):
        return {
            "schema": c.SCHEMA,
            "namespace": token("demo"),
            "exposed": [],
            "slots": [z.enroll() for z in (self.a, *more)],
            "closed": [],
        }

    def args(self, book=None):
        self.a.decide(self.series() if book is None else book)
        return self.a.resolve(self.keys)

    def test_stage_isolation_and_no_leakage(self):
        a = self.a
        book = self.series()
        pin = a.store("ledger.json", book)["sha256"]
        self.assertIsNone(c.preflight(a.root, pin)["scores"])
        a.decide(book)
        self.assertEqual(c.preflight(a.root, pin, a.s)["stage"], "decision")
        args = a.resolve(self.keys)
        r = c.audit(*args, stage_next=True)
        self.assertEqual(r["enterprise"], "pending")
        self.assertFalse(r["rankable"])
        self.assertEqual(r["critical_escaped_parents"], 1)
        self.assertNotIn(a.event["exposure"], str(r))
        self.assertNotIn("d0", str(r["products"]))
        self.assertEqual(r["products"]["DDR5"]["components"], 3)
        self.assertEqual(
            r["products"]["DDR5"]["miss_given_failed_component"]["observed"], [1, 1]
        )
        path = a.root / "next-ledger.json"
        self.assertEqual(sha(path.read_bytes()), r["next_ledger_sha256"])
        with self.assertRaises(FileExistsError):
            c.audit(*args, stage_next=True)

    def test_series_matrix_chains_all_tracks(self):
        b = Cut(self.root, 1, "new-site", "HBM3")
        d = Cut(self.root, 2, "held-product", "HBM4")
        book = self.series(b, d)
        for z in (self.a, b, d):
            z.decide(book)
            report, book = c.close(*z.resolve(self.keys))
        self.assertEqual(report["slot"], 3)
        for z in (self.a, b, d):
            self.assertEqual(report["completed_cuts"][z.track][z.product], 1)
        self.assertIsNone(report["completed_cuts"]["new-site"]["DDR5"])
        book["closed"][0]["as_of_hour"] += 1
        with self.assertRaises(ValueError):
            c.validate_ledger(book)

    def test_relabel_same_wafer_in_future_test_or_dev(self):
        b = Cut(self.root, 1)
        for index in (2, 4):
            old = b.ids[index]["keys"]["wafer"]
            b.ids[index]["keys"]["wafer"] = self.a.ids[0]["keys"]["wafer"]
            with self.assertRaises(ValueError):
                c.audit(*self.args(self.series(b)))
            b.ids[index]["keys"]["wafer"] = old

    def test_aliased_physical_unit_in_slot(self):
        self.a.ids[1]["keys"]["lot"] = self.a.ids[0]["keys"]["lot"]
        with self.assertRaises(ValueError):
            c.audit(*self.args())

    def test_existing_exposure_rejected_on_closure(self):
        b = Cut(self.root, 1)
        _, book = c.close(*self.args(self.series(b)))
        b.event["exposure"] = self.a.event["exposure"]
        b.decide(book)
        with self.assertRaises(ValueError):
            c.audit(*b.resolve(self.keys))

    def test_historical_exposure_rejected(self):
        book = self.series()
        book["exposed"] = [self.a.ids[0]["keys"]["die"]]
        with self.assertRaises(ValueError):
            c.audit(*self.args(book))

    def test_late_development_label(self):
        self.a.dev[0]["observations"][0]["known_at"] = 98
        with self.assertRaises(ValueError):
            c.audit(*self.args())

    def test_shared_development_event(self):
        self.a.event["exposure"] = self.a.dev[0]["observations"][0]["exposure"]
        with self.assertRaises(ValueError):
            c.audit(*self.args())

    def test_late_feature(self):
        self.a.features[0]["known_at"] = 101
        with self.assertRaises(ValueError):
            c.audit(*self.args())

    def test_enrollment_mutated_after_pin(self):
        book = self.series()
        self.a.frame["horizon_hours"] = 12
        with self.assertRaises(ValueError):
            c.audit(*self.args(book))

    def test_reviewer_roles_and_swapped_decision(self):
        args = self.args()
        with self.assertRaises(ValueError):
            c.audit(*args[:-1], args[-2])
        self.a.actions["d0"] = False
        self.args()
        with self.assertRaises(ValueError):
            c.audit(*args)

    def test_censored_under_complete_row(self):
        self.a.followup[3]["stop_hour"] = 124
        r = c.audit(*self.args())["products"]["DDR5"]
        self.assertEqual(r["escape_given_released_component"]["worst_case"], [2, 3])
        self.assertEqual(r["miss_given_failed_component"]["worst_case"], [2, 2])
        self.assertFalse(r["diagnostic_checks"]["complete_followup"])

    def test_denominator_and_unknown_adversarial_assignment(self):
        cfg = {"miss_ppm": 50000, "escape_ppm": 20000}
        groups = {
            1: [(False, True), (True, None)],
            2: [(True, None)],
            3: [(False, None)],
            4: [(False, True)],
        }
        r = c.risk(groups, cfg, 0.05)
        m = r["miss_given_failed_component"]
        self.assertEqual(m["observed"], [0, 2])
        self.assertEqual(m["worst_case"], [2, 3])
        self.assertEqual(m["zero_event_minimum"], 59)
        empty = c.risk({0: [(False, False)]}, cfg, 0.05)
        self.assertIsNone(empty["escape_given_released_component"]["iid_upper"])
        self.assertFalse(empty["miss_given_failed_component"]["below_target"])

    def test_all_hold_cannot_pass(self):
        self.a.actions = dict.fromkeys(self.a.actions, False)
        r = c.audit(*self.args())["products"]["DDR5"]
        self.assertFalse(r["diagnostic_checks"]["capacity"])
        self.assertIsNone(r["escape_given_released_component"]["iid_upper"])
        self.assertFalse(r["all_diagnostics_met"])

    def test_unavailable_at_enrollment(self):
        self.a.history[1]["observations"][0]["known_at"] = 99
        with self.assertRaises(ValueError):
            c.audit(*self.args())

    def test_real_status_change_after_enrollment_keeps_membership(self):
        self.a.units[1]["prior_failure"] = False
        self.a.history[1]["observations"][0]["known_at"] = 99
        book = self.series()
        self.a.units[1]["prior_failure"] = True
        self.a.frame["roster_source"] = self.a.store("decision/update", self.a.units)
        result = c.audit(*self.args(book))
        self.assertEqual(
            result["products"]["DDR5"]["baseline_strata"]["recurrence"]["dies"], 1
        )

    def test_inconsistent_identifier_role(self):
        self.a.event["exposure"] = self.a.history[1]["observations"][0]["parent"]
        with self.assertRaises(ValueError):
            c.audit(*self.args())

    def test_cross_phase_reference_fails_before_open(self):
        a = self.a
        book = self.series()
        a.decide(book)
        import json

        row = json.loads((a.root / "decision.json").read_bytes())
        row["features_source"]["file"] = "outcome/does-not-exist"
        pin = a.store("decision.json", row)["sha256"]
        with self.assertRaises(ValueError):
            c.preflight(a.root, a.b, pin)

    def test_historical_dev_to_test_at_new_cut(self):
        b = Cut(self.root, 1)
        _, book = c.close(*self.args(self.series(b)))
        b.event["exposure"] = self.a.dev[0]["observations"][0]["exposure"]
        b.decide(book)
        with self.assertRaises(ValueError):
            c.audit(*b.resolve(self.keys))

    def test_late_slot_not_admitted_in_parallel(self):
        b = Cut(self.root, 1)
        book = self.series(b)
        b.decide(book)
        with self.assertRaises(ValueError):
            c.audit(*b.resolve(self.keys))

"""Synthetic import only. No candidate invocation, endpoint, credential or sealed case."""

import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import encode, sha
from v16 import replicate as r


def pin(x):
    return sha(encode(x))


class Replication(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.labels = {"nonce": pin("salt"), "y": [0, 1] * 12, "opened": 1000}
        self.p = {
            "version": "replicate-events-v1",
            "frozen": 10,
            "budget": deepcopy(r.BUDGET),
            "rounds": 3,
            "seed": 8132,
            "contract": pin("prompt"),
            "scorer": pin("judge"),
            "alpha": 0.05,
            "win_assumption": 0.7,
            "endpoint": "cluster-brier",
            "labels_pin": pin(self.labels),
            "blocked": [pin("prior")],
            "slots": [
                {"vendor": v, "config": pin(v), "absence": None}
                if v in ("OpenAI", "Anthropic")
                else {"vendor": v, "config": None, "absence": "quota"}
                for v in r.VENDORS
            ],
            "events": [
                {
                    "input": pin(("x", i)),
                    "parent": pin(("incident", i // 2)),
                    "sources": [pin(("lot", i // 4))],
                }
                for i in range(24)
            ],
        }
        self.prepare()

    def prepare(self):
        self.p["labels_pin"] = pin(self.labels)
        self.pp = pin(self.p)
        self.s = {"plan": self.pp, "sealed": 999, "stopped": False, "runs": []}
        for j, (k, who) in enumerate(r.schedule(self.p)):
            row = {
                "round": k,
                "slot": who,
                "config": self.p["slots"][who]["config"],
                "plan": self.pp,
                "contract": self.p["contract"],
                "scorer": self.p["scorer"],
                "budget": deepcopy(r.BUDGET),
                "session": pin(("sess", j)),
                "receipt": pin(("r", j)),
                "started": 20 + j * 10,
                "elapsed_ms": 6500,
                "included": True,
                "credits": False,
                "extra_spend": 0,
                "fresh": True,
                "tokens": 4000,
                "status": "ok",
                "source": pin(("source", j)),
                "ppm": [10**6 * (y if who == 0 else 1 - y) for y in self.labels["y"]],
            }
            self.s["runs"].append(row)
        self.first = self.s["runs"][0]

    def evaluate(self):
        for name, x in [("plan", self.p), ("run", self.s), ("labels", self.labels)]:
            (self.root / (name + ".json")).write_bytes(encode(x))
        return r.audit(self.root, self.pp, pin(self.s))

    def test_independent_denominator(self):
        d = self.evaluate()
        self.assertEqual(
            (d["calls"], d["rows"], d["parents"], d["components"]), (6, 24, 12, 6)
        )
        self.assertEqual(d["holm_family"], 15)
        x = next(t for t in d["contrasts"] if t["p"] is not None)
        self.assertEqual(x["nonzero"], 6)
        self.assertEqual(x["p"], 0.03125)
        self.assertEqual(x["holm"], 0.46875)
        self.assertEqual(sum(a["score"] is None for a in d["slots"]), 4)
        self.assertFalse(d["rankable"])

    def test_training_leak(self):
        self.p["events"][4]["sources"].append(self.p["blocked"][0])
        self.prepare()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_shared_exposure(self):
        self.p["events"][0]["sources"].extend(
            [self.p["events"][4]["sources"][0], self.p["events"][8]["sources"][0]]
        )
        self.prepare()
        self.assertEqual(self.evaluate()["components"], 4)

    def test_replayed_session_receipt_or_source(self):
        for field in ("session", "receipt", "source"):
            self.prepare()
            self.s["runs"][1][field] = self.first[field]
            with self.assertRaises(ValueError):
                self.evaluate()

    def test_updated_pin(self):
        self.p["seed"] += 1
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_change_label(self):
        self.labels["y"][0] = 1
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_no_shortcuts(self):
        for name, value in [
            ("credits", True),
            ("included", False),
            ("extra_spend", 0.01),
            ("tokens", 64001),
            ("tokens", True),
            ("started", 1),
            ("fresh", False),
            ("config", pin("other")),
            ("plan", pin("new")),
            ("elapsed_ms", 240001),
            ("contract", pin("other")),
            ("scorer", pin("other")),
        ]:
            self.prepare()
            self.first[name] = value
            with self.assertRaises(ValueError, msg=name):
                self.evaluate()

    def test_budget(self):
        self.first["budget"]["tokens"] = 4000
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_partial(self):
        self.s["runs"].pop()
        with self.assertRaises(ValueError):
            self.evaluate()
        self.s["stopped"] = True
        d = self.evaluate()
        self.assertFalse(d["complete"])
        self.assertTrue(all(z["p"] is None for z in d["contrasts"]))

    def test_quota_without_dispatch(self):
        self.s["runs"][0] = {
            "slot": self.first["slot"],
            "round": self.first["round"],
            "status": "quota",
        }
        d = self.evaluate()
        self.assertEqual(d["calls"], 5)
        self.assertIsNone(d["slots"][self.first["slot"]]["score"])

    def test_bad_prediction(self):
        self.first["ppm"][0] = True
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_timeout(self):
        self.first.update(status="timeout", ppm=None, source=None, elapsed_ms=240000)
        d = self.evaluate()
        self.assertIsNone(d["slots"][self.first["slot"]]["score"])
        self.assertTrue(all(z["p"] is None for z in d["contrasts"]))

    def test_same_vendor(self):
        self.p["slots"][1].update(config=None, absence="route")
        self.p["slots"].append(
            {"vendor": "OpenAI", "config": pin("variant"), "absence": None}
        )
        self.prepare()
        x = self.evaluate()
        self.assertFalse(x["cross_vendor"])
        self.assertTrue(all(q["p"] is None for q in x["contrasts"]))

    def test_precommit(self):
        self.p["rounds"] = 2
        with self.assertRaises(ValueError):
            self.prepare()
            self.evaluate()

    def test_exact(self):
        self.assertAlmostEqual(r.sign_p(3, 3), 1.0)
        self.assertAlmostEqual(r.sign_p(2, 8), 0.109375)
        self.assertEqual(r.power(6, 3, 0.70), 0)
        self.assertAlmostEqual(r.power(67, 3, 0.70), 0.8185227482547798, places=7)
        self.assertEqual(
            r.adjust([0.001, 0.04, None, 0.005]), [0.004, 0.08, None, 0.015]
        )

    def test_no_vendor(self):
        for k in self.p["slots"]:
            k.update(config=None, absence="route")
        self.pp = pin(self.p)
        self.s.update(plan=self.pp, runs=[])
        d = self.evaluate()
        self.assertEqual(d["calls"], 0)
        self.assertFalse(d["cross_vendor"])
        self.assertFalse(d["complete"])
        self.assertEqual(d["min_nonzero_to_reach_first_gate"], 10)
        self.assertTrue(all(z["score"] is None for z in d["slots"]))

    def test_uneven_repeated_rows(self):
        z = r.cluster_loss(
            [0, 0, 0, 0], [1, 1, 0, 0], ["a", "a", "b", "c"], [1, 1, 1, 2]
        )
        self.assertEqual(z, {1: 0.5, 2: 0})

    def test_no_timestamp_or_order_override(self):
        self.s["sealed"] = self.labels["opened"]
        with self.assertRaises(ValueError):
            self.evaluate()
        self.prepare()
        self.s["runs"].reverse()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_excess_ledger(self):
        self.first.update(status="over_budget", ppm=None, source=None, tokens=64001)
        x = self.evaluate()
        self.assertIsNone(x["slots"][self.first["slot"]]["score"])
        self.assertEqual(x["calls"], 6)

    def test_stopped_early(self):
        self.first.update(status="aborted", ppm=None)
        with self.assertRaises(ValueError):
            self.evaluate()
        self.s.update(runs=[self.first], stopped=True)
        self.assertTrue(self.evaluate()["aborted"])

    def test_duplicate_sample(self):
        self.p["events"][0]["input"] = self.p["events"][1]["input"]
        self.prepare()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_full_six_vendor_synthetic(self):
        for k in self.p["slots"]:
            k.update(config=pin(k["vendor"]), absence=None)
        self.prepare()
        z = self.evaluate()
        self.assertTrue(z["complete"])
        self.assertEqual(
            (
                z["complete_vendors"],
                z["calls"],
                z["positive_parents"],
                z["positive_components"],
            ),
            (6, 18, 12, 6),
        )
        self.assertEqual(len(z["contrasts"]), 15)
        self.assertFalse(z["rankable"])

"""No network, private reserve, EDA installation, subscription or third-party Python modules required."""

import itertools
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v9 import catalog, checks, challenge, evidence, fab, holdout, stress, pairs
from v6.seal import read, unique
from v9.statistics9 import resample


class V9(unittest.TestCase):
    def test_scope(self):
        rows = list(catalog.rows())
        self.assertEqual(len(rows), 102)
        self.assertEqual(len(set(r["id"] for r in rows)), 102)
        self.assertEqual(
            Counter(r["priority"] for r in rows),
            {"P0": 6, "P1": 27, "P2": 45, "P3": 24},
        )
        self.assertEqual(
            [r["id"] for r in rows if r["mode09"] == "方法参照"], ["B067", "B068"]
        )
        self.assertEqual(len({r["limit_or_next"] for r in rows}), 102)

    def test_control_mutants(self):
        d = checks.examples()
        self.assertEqual(d["rtl"]["masks_only"]["killed"], 3)
        self.assertFalse(d["rtl"]["all"]["passed"])
        self.assertTrue(d["rtl"]["minimal"]["passed"])
        self.assertEqual(d["fv"]["vacuous"]["unsafe"], 48)
        self.assertEqual(d["spec"]["one_early"]["unsafe"], 30)

    def test_strict_types(self):
        for bad in ({}, {"a": True}, {"a": 1.0}, {"a": 1, "b": 0}):
            with self.assertRaises(ValueError):
                checks.grade("spec", {"a": 1}, bad)
        with self.assertRaises(ValueError):
            checks.grade("fv", {"a": [1]}, {"a": [True]})
        with self.assertRaises(ValueError):
            checks.grade("rtl", {"a": ["b"]}, ["b", "b"])
        with self.assertRaises(ValueError):
            json.loads('{"k":1,"k":2}', object_pairs_hook=unique)

    def test_exact_against_independent_exhaustion(self):
        x = next(challenge.instances())
        opts = [[]] + [[j] for j in range(x["n"])]
        scores = [
            challenge.benefit(x, v)
            for v in itertools.product(opts, repeat=3)
            if challenge.feasible(x, v)
        ]
        self.assertEqual(max(scores), challenge.repair_labels(x)[0])
        self.assertFalse(challenge.feasible(x, [[True], [0], [0]]))

    def test_current_defects_are_mandatory(self):
        x = next(stress.cases())
        self.assertIsNotNone(stress.outcome(x, x["start"]))
        for v in (
            [[0, 0], [], [], [], []],
            [[]] * 5,
            [[True], [], [], [], []],
            [[0, 1]] * 5,
            [[100], [], [], [], []],
            None,
        ):
            self.assertIsNone(stress.outcome(x, v))

    def test_stress_rejects_fake_optimum(self):
        x = next(stress.cases())
        p = read(stress.LOCK)["optima"][0]
        with self.assertRaises(ValueError):
            stress.grade([x], [p["best"] - 1], [p["witness"]])
        self.assertEqual(
            stress.grade([x], [p["best"]], [None])["overall"]["feasible"], 0
        )

    def test_controller_alias_isolation(self):
        y = evidence.controller_cases()
        self.assertEqual(y[14:], y[:12])
        self.assertEqual(challenge.ratio([[1, 1, 3]], [1])["exact"], 1)
        with self.assertRaises(ValueError):
            challenge.ratio([[2, 4, 1]], [2], [0, 1])
        with self.assertRaises(ValueError):
            challenge.ratio([[1, 2]], [False])

    def test_review_ties(self):
        y = [1, 0, 1, 0]
        x = fab.risk(y, [1] * 4)
        self.assertEqual(x["ap"], 0.5)
        self.assertEqual(x["recall_at_budget"], 0.25)
        self.assertEqual(fab.risk(y, [3, 0, 3, 0])["ap"], 1)

    def test_shape_and_finiteness(self):
        for p in ([False], [float("nan")], [float("inf")], [], [1e11]):
            with self.assertRaises(ValueError):
                challenge.score("cmp", [], [0], p)
        self.assertEqual(
            fab.regression([1, 2, 3], [0, 2, 8]), {"mae": 2, "mse": 26 / 3, "p95": 5}
        )

    def test_clusters_not_rows(self):
        d = resample(
            [1, 2, 3],
            [1, 2, 3],
            [0, 1, 2],
            [3, 3, 4],
            lambda y, p: fab.regression(y, p)["mae"],
            50,
        )
        self.assertEqual((d["groups"], d["delta"], d["lo"], d["hi"]), (2, -1, -1, -1))

    def test_locked_position(self):
        g = {"x": (0, "timing", "a", "A"), "y": (0, "timing", "a", "B")}
        r = pairs.grade(g, [dict(id=i, choice="A") for i in g])
        self.assertEqual(r["timing"]["position_locked"], 1)
        self.assertEqual(r["timing"]["both"], 0)

    def test_holdout_commitment(self):
        with self.assertRaises(ValueError):
            holdout.check({"inputs": [], "optimal": []}, read("data/v9/reserve.json"))
        with self.assertRaises(ValueError):
            holdout.create(Path("runs/forbidden.json"))

    def test_ceiling_flags(self):
        from v9.discrimination import flag, comparison

        self.assertEqual(flag(10, 10), "observed_ceiling")
        self.assertEqual(flag(0, 10), "observed_floor")
        self.assertEqual(flag(None, 10), "incomplete")
        c = comparison([[1, 5], [1, 4]], [0, 1], [0, 1])
        self.assertEqual(c["flag"], "constant_reaches_ceiling")
        self.assertEqual([c["win"], c["tie"], c["loss"]], [0, 1, 1])
        with self.assertRaises(ValueError):
            flag(0, 0)

    def test_public_package(self):
        self.assertEqual(evidence.integrity(), read(evidence.LOCK))
        d = evidence.verify()
        self.assertFalse(d["rankable"])
        self.assertEqual(d["enterprise"], "pending")
        self.assertEqual(d["stress"]["overall"]["exact"], 20)
        self.assertEqual(d["calibration"]["etch"], "invalid_or_unstable")

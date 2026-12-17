"""Independent checks for the public synthetic fabrication diagnostics."""

from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v4 import metrology as m


def _data(case):
    return json.loads(case["prompt"].rsplit("\nDATA\n", 1)[-1])


def _count_changes(a, b):
    if type(a) is dict:
        assert set(a) == set(b)
        return sum(_count_changes(a[k], b[k]) for k in a)
    if type(a) is list:
        assert len(a) == len(b)
        return sum(_count_changes(v, w) for v, w in zip(a, b))
    return int(a != b)


def _closure(data):
    """Independent forward propagation over every visible receipt to fixed point."""
    exposed = defaultdict(set)
    incomplete = defaultdict(set)
    chamber, recipe, start, end = data["alert"]
    alert_minutes = set(range(start, end))
    seen = set()
    for source, tool, route, lo, hi, time in data["visits"]:
        if time > data["C"]:
            continue
        seen.add(source)
        if [tool, route] != [chamber, recipe]:
            continue
        if lo is None or hi is None:
            incomplete[source].add(source)
        elif alert_minutes.intersection(range(lo, hi)):
            exposed[source].add(source)
    for source, t in data["sources"]:
        if t is None or t > data["C"] or source not in seen:
            incomplete[source].add(source)
    active = [(p, q, n) for p, q, n, t in data["receipts"] if t <= data["C"]]
    balance = Counter()
    for _, q, n in active:
        balance[q] += n
    for q, expected in data["units"]:
        if balance[q] != expected:
            incomplete[q].add(q)
    for _ in range(len(data["units"])):
        for p, q, _ in active:
            exposed[q] |= exposed[p]
            incomplete[q] |= incomplete[p]
    return {
        u: {
            "action": "CONTAIN" if exposed[u] else "RECHECK" if incomplete[u] else "RELEASE",
            "evidence": [sorted(exposed[u]), sorted(incomplete[u])],
        }
        for u in data["ship"]
    }


class TestFabrication(unittest.TestCase):
    def test_matched_counterfactual(self):
        for seed in (-1, 0, 7301, 20261217):
            cases = m.cases(seed)
            self.assertEqual(m.cases(seed), cases)
            self.assertEqual(len({t["id"] for t in cases}), 32)
            pairs = defaultdict(list)
            for case in cases:
                self.assertEqual(set(case), {"id", "family", "cluster", "prompt"})
                self.assertTrue(case["id"].startswith("fab-"))
                pairs[case["cluster"]].append(case)
                answer = m.reference(case)
                self.assertTrue(m.grade(case, answer)["passed"])
                self.assertFalse(m.grade(case, m.mutant(case))["passed"])
                self.assertEqual(m.reference(dict(case, id="blind", cluster="blind")), answer)
            self.assertEqual(len(pairs), 16)
            for first, second in pairs.values():
                self.assertEqual(first["family"], second["family"])
                self.assertEqual(_count_changes(_data(first), _data(second)), 1)
                a, b = m.reference(first), m.reference(second)
                self.assertEqual(set(a), set(b))
                self.assertTrue(any(a[u]["action"] != b[u]["action"] for u in a))

    def test_hand_calculated_retention(self):
        # Expected changed-lot decisions and corrected medians in milli-units.
        expected = [
            (("RECHECK", 23000), ("HOLD", 24000)),
            (("RELEASE", 17000), ("RECHECK", 18000)),
            (("HOLD", 28500), ("RECHECK", None)),
            (("RELEASE", 13000), ("RECHECK", None)),
            (("RELEASE", 15000), ("RECHECK", None)),
            (("RELEASE", 17800), ("RECHECK", 18600)),
            (("RELEASE", 11000), ("RECHECK", None)),
            (("RELEASE", 12000), ("RECHECK", None)),
        ]
        for mode, pair in enumerate(expected):
            for variant, want in enumerate(pair):
                tables = m._screen(random.Random(732), mode, variant)
                turns = m._screen_reference(tables)
                other = m._screen_reference(m._screen(random.Random(732), mode, 1 - variant))
                changed = [k for k in turns if turns[k] != other[k]]
                self.assertEqual(len(changed), 1)
                result = turns[changed[0]]
                self.assertEqual((result["action"], result["evidence"][2]), want)
                if mode == 7 and variant:
                    self.assertIsNone(result["evidence"][1])

    def test_reference_join_and_null(self):
        rows = dict(
            C=106, runs=[["r", "L", "T", 100, "64"]],
            reads=[["r", "w", 15], ["r", "x", 14], ["r", "y", 18]],
            refs=[
                ["a", "T", 99, "64", None], ["b", "T", 101, "128", 100],
                ["c", "T", 99, "128", 100], ["d", "U", 101, "64", 100],
                ["e", "T", 102, "64", 100], ["f", "T", 98, "64", 100],
            ])
        verdict = m._screen_reference(rows)["L"]
        self.assertEqual(verdict, dict(action="RECHECK", evidence=["a", "e", None]))
        rows["refs"][0][4] = 101
        # Corrected value is 14 1/3. Integer conversion must floor once.
        self.assertEqual(m._screen_reference(rows)["L"]["evidence"], ["a", "e", 14333])

    def test_forward_vs_reverse_trace(self):
        for seed in range(20):
            for case in m.cases(seed):
                if case["family"] == "fab-genealogy":
                    self.assertEqual(m.reference(case), _closure(_data(case)))

    def test_exposure_and_missing_lineage_survive_together(self):
        data = dict(C=100, alert=["x", "r", 40, 55],
                    visits=[["a", "x", "r", 33, 41, 52],
                            ["a", "y", "r", 41, 47, 52],
                            ["b", "x", "r", 12, 40, 51]],
                    sources=[["a", None], ["b", 96]],
                    units=[["p", 2], ["u", 2], ["v", 1]],
                    receipts=[["a", "p", 1, 91], ["b", "p", 1, 101],
                              ["p", "u", 2, 94], ["b", "v", 1, 100]],
                    ship=["u", "v"])
        self.assertEqual(m._trace_reference(data), {
            "u": dict(action="CONTAIN", evidence=[["a"], ["a", "p"]]),
            "v": dict(action="RELEASE", evidence=[[], []]),
        })

    def test_critical_malformed_and_overcontainment(self):
        observed = set()
        for case in m.cases(257):
            truth = m.reference(case)
            for k, val in truth.items():
                action = val["action"]
                observed.add(action)
                if action != "RELEASE":
                    # Missing rows and bad evidence cannot erase a recognisable escape.
                    result = m.grade(case, {k: {"action": "RELEASE"}})
                    self.assertTrue(result["critical"])
                    self.assertEqual(result["reason"], "unsafe_release"
                                     if action == "RECHECK" else "critical_escape")
                else:
                    wrong = deepcopy(truth)
                    wrong[k]["action"] = "RECHECK"
                    result = m.grade(case, wrong)
                    self.assertEqual(result, dict(passed=False, critical=False,
                                                  reason="unnecessary_restriction"))
                wrong = deepcopy(truth)
                wrong[k]["evidence"] = [float("nan")]
                self.assertFalse(m.grade(case, wrong)["passed"])
                if case["family"] == "fab-retention" and val["evidence"][2] is not None:
                    wrong[k]["evidence"] = val["evidence"][:2] + [float(val["evidence"][2])]
                    self.assertFalse(m.grade(case, wrong)["passed"])
            for bad in (None, "{}", [], True, 1, {}, {k: {"action": []}},
                        dict(truth, extra=[])):
                self.assertFalse(m.grade(case, bad)["passed"])
        self.assertEqual(observed, {"RECHECK", "HOLD", "CONTAIN", "RELEASE"})


if __name__ == "__main__":
    unittest.main()

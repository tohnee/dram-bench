"""Held-out, no-access-to-source checks for aggregate process evidence."""

import sys
import unittest
from itertools import combinations
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import read
from v16 import plant
from v16.plant_metrics import audit_queue, disjoint, queue, quota


class ProcessReview(unittest.TestCase):
    def test_distinct_positive_group_expectation(self):
        rows = [
            (1, 0.8, "A"),
            (1, 0.5, "A"),
            (0, 0.5, "A"),
            (1, 0.5, "B"),
            (1, 0.5, "B"),
            (1, 0.5, "C"),
        ]
        z = quota(rows, 3)
        selections = [(rows[0], *x) for x in combinations(rows[1:], 2)]
        self.assertAlmostEqual(
            z["positive_groups_found"],
            mean(len({g for y, p, g in sample if y}) for sample in selections),
        )
        self.assertAlmostEqual(
            z["hits"], mean(sum(y for y, p, g in sample) for sample in selections)
        )
        self.assertEqual(z, quota(rows[::-1], 3))

    def test_do_not_reward_single_class_groups(self):
        z = queue([(1, 0.2, "A"), (1, 0.2, "A"), (0, 0.2, "B"), (0, 0.2, "B")])
        self.assertEqual(z["ap"], 0.5)
        self.assertEqual(z["mixed_groups"], 0)
        self.assertIsNone(z["macro_positive_group_ap"])
        self.assertEqual(z["drop_one_group_ap"]["defined"], 1)
        audit_queue(z)
        null = queue([(0, 0, "A"), (0, 0, "B")])
        self.assertIsNone(null["review"]["10"]["recall"])
        self.assertIsNone(null["ap"])
        audit_queue(null)

    def test_no_group_leakage(self):
        disjoint([1, 1], [2, 2])
        for a, b in (([2], [2]), ([1, 2], [2, 3]), ([], [2])):
            with self.assertRaises(ValueError):
                disjoint(a, b)
        with self.assertRaises(ValueError):
            plant.grouped_by_run([(1, 0.3, 1), (0, 0.2, 1)])
        with self.assertRaises(ValueError):
            plant.profile({}, [1], [1])

    def test_no_test_labels_in_profile(self):
        # Visible scalar 5, historical offsets +2 and +4; hidden measurement 8.
        a, b = (0, 0), (0, 1)
        data = {1: [({a: 1}, {b: 3})], 2: [({a: 2}, {b: 6})], 3: [({a: 5}, {b: 8})]}
        self.assertEqual(plant.profile(data, [1, 2], [3])["development_profile"], [0])
        data[3][0][1][b] = 11
        self.assertEqual(plant.profile(data, [1, 2], [3])["development_profile"], [3])

    def test_clean_history_not_conditioned_on_current_label(self):
        self.assertTrue(plant.clean_history({2, 10, 11}, 10))
        self.assertFalse(plant.clean_history({3}, 10))
        self.assertFalse(plant.clean_history({9}, 10))

    def test_input_guards(self):
        for h in [
            (True, 0.2, 1),
            (1, True, 1),
            (0, 1.001, 2),
            (0, float("nan"), 1),
            (0, 0.1, None),
        ]:
            with self.assertRaises(ValueError):
                queue([h, (0, 0, 0)])

    def test_summary_rejects_silent_edits(self):
        self.assertFalse(plant.verify()["rankable"])
        for path, value in [
            ("B118.ranking.knn5.review.10.hits", 34),
            ("B118.ranking.knn5.review.10.recall", False),
            ("B118.per_run.prevalence.ap", 0.1),
            ("B121.ranking.submitted.all.ap", 1.0),
            ("B118.ranking.knn5.review.10.positive_groups_found", 11),
            ("B118.ranking.knn5.review.10.risk_remaining", 0.0),
            ("B119.mae.development_profile.worst", 0.0),
            ("B121.ranking.submitted.all.drop_one_group_ap.defined", 7),
            ("B121.ranking.submitted.after_7d_without_recorded_alarm.positive", 44),
            ("X29.shared_after", 1),
            (
                "X29.first_five_only.whole_test.over_development_q99.review.1.false_alarms",
                -3,
            ),
            ("eligible_for_ranking", True),
        ]:
            with self.subTest(path=path):
                d = read(plant.RESULT)
                node = d
                parts = path.split(".")
                for k in parts[:-1]:
                    node = node[k]
                node[parts[-1]] = value
                with self.assertRaises(ValueError):
                    plant.audit_summary(d)


if __name__ == "__main__":
    unittest.main()

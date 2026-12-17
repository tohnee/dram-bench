"""Reproduce legacy shortcut controls without contacting a model."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v4 import history as h


class HistoricalValidity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = h.audit()

    def test_id_overlap_and_template_grouping(self):
        self.assertEqual(
            self.report["v1"],
            {"recorded": 600, "unique_suite_ids": 152, "common_with_v2": 152},
        )
        v2 = self.report["v2"]
        self.assertEqual((v2["n"], v2["passed"]), (699, 692))
        self.assertEqual(v2["unsampled_seen_family"], v2["unsampled"])
        self.assertEqual(v2["unsampled"], 3579)
        self.assertEqual(v2["per_suite"]["layout158"]["families"], 20)
        self.assertEqual(v2["quantitative_bank"]["language_pairs"], 400)
        self.assertEqual(v2["quantitative_sample"]["language_pairs"], 20)

    def test_numeric_negative_control(self):
        # Historic six-digit formatting prevents exact recovery for every option set.
        v2 = self.report["v2"]
        for subset, n, hits, first in (
            ("sample", 320, 304, 309),
            ("bank", 3899, 3658, 3766),
        ):
            got = v2["quantitative_" + subset]
            self.assertEqual((got["id_only_pass"], got["distinct_prompts"]), (n, n))
            self.assertEqual(
                (got["options_only_single"], got["options_only_single_pass"]),
                (hits, hits),
            )
            self.assertEqual(got["options_only_first_or_A_pass"], first)
        with self.assertRaises(ValueError):
            h.options("x A)1 B)1 C)1 D)2")

    def test_option_controls_ignore_prompt_and_position(self):
        text = " A)53.1553 B)33.222 C)37.6516 D)44.296"
        self.assertEqual(h.option_candidates(h.options("no stem" + text)), ["D"])
        self.assertEqual(h.option_candidates(h.options("other" + text)[::-1]), ["A"])
        self.assertEqual(h.option_candidates([0.7, 1, 3.25, 55]), [])

    def test_dpb_baselines_and_zero_cells(self):
        d = self.report["dpb"]
        self.assertEqual((d["n"], d["cells"], d["critical"]), (72, 72, 7))
        self.assertEqual(d["K_first_pass"], 12)
        self.assertEqual(d["K_first_control"]["correct_by_form"], [3] * 4)
        self.assertEqual(d["K_first_control"]["all_positions_correct"], 0)
        self.assertEqual(
            (d["D_insufficient_offered"], d["D_insufficient_expected"]), (12, 0)
        )
        self.assertEqual(d["G_zero_violations"], 0)
        self.assertEqual(d["E_mapping"], 12)
        self.assertEqual(d["X_gold_sizes"], [4])

    def test_engineering_denominators(self):
        r = self.report["v3"]
        self.assertEqual((r["recorded_clusters"], r["full_final_suites"]), (17, 6))
        self.assertEqual((r["swe_reused_repo_cases"], r["swe_reused_task_ids"]), (4, 0))
        self.assertEqual(r["fab_critical_episodes"], {"A": 4, "B": 5})
        self.assertEqual(
            (r["fab_critical_lots_both"], r["fab_critical_lots_union"]), (2, 18)
        )

    def test_four_forms_unchanged_meaning_and_no_key_field(self):
        original = {x["id"]: x for x in h.knowledge()}
        forms, truth = h.k_challenge(51)
        self.assertEqual(forms, h.k_challenge(51)[0])
        self.assertNotEqual(forms, h.k_challenge(52)[0])
        self.assertEqual(len(truth), 48)
        positions = {k: [] for k in original}
        for form in forms:
            self.assertEqual(len(form), 12)
            self.assertEqual({truth[row["id"]][0] for row in form}, set(original))
            for row in form:
                self.assertEqual(set(row), {"id", "prompt"})
                self.assertNotIn("case_nonce", row["prompt"])
                key, gold = truth[row["id"]]
                stem, answers, tail = h.k_parts(row["prompt"])
                src, opts, fmt = h.k_parts(original[key]["prompt"])
                self.assertEqual((stem, set(answers), tail), (src, set(opts), fmt))
                positions[key].append(answers.index(gold))
        self.assertTrue(all(sorted(p) == [0, 1, 2, 3] for p in positions.values()))

    def test_k_score_fixed_denominator_and_invalid_submission(self):
        _, key = h.k_challenge(9)
        answers = {tag: {"answer": gold} for tag, (_, gold) in key.items()}
        self.assertEqual(h.k_score(9, answers)["all_positions_correct"], 12)
        tag = next(iter(key))
        answers[tag]["extra"] = True
        self.assertEqual(h.k_score(9, answers)["all_positions_correct"], 11)
        del answers[tag]
        self.assertEqual(h.k_score(9, answers)["missing"], 1)
        self.assertEqual(h.k_score(9, answers)["all_positions_correct"], 11)
        with self.assertRaises(ValueError):
            h.k_score(9, {"unknown": {}})
        with self.assertRaises(ValueError):
            json.loads('{"a":0,"a":1}', object_pairs_hook=h.unique_object)


if __name__ == "__main__":
    unittest.main()

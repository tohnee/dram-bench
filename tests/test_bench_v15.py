"""Regression tests use fabricated records only where testing controlled intake."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import digest, encode, read
from v15 import (
    audit,
    burst,
    evidence,
    field,
    lab,
    lots,
    maps,
    pairs,
    panel,
    rig,
    risk,
    timing,
    vqa,
)
from v15.pack import R


class Trials(unittest.TestCase):
    def test_plan(self):
        p = panel.check()
        self.assertEqual(len(set(map(tuple, p["order"]))), 9)
        self.assertEqual(p["unissued"], 72)
        self.assertEqual(p["budget"]["extra_spend"], 0)
        self.assertNotIn("query", str(p["seal"]))

    def test_pooled_tie(self):
        self.assertEqual(risk.quota([(1, 1), (1, 0), (1, 1), (1, 0)], 25)["risk"], 0.5)

    def test_unavoidable(self):
        d = risk.quota([(0, 0), (0, 1), (1, 1), (1, 1)], 50)
        self.assertEqual(d["minimum_possible_risk"], 0.5)
        self.assertEqual(d["avoidable_risk"], 0)

    def test_empty_release(self):
        t = risk.metrics("rtl", [{"group": "x", "y": [1]}] * 4, [[1]] * 4)
        self.assertIsNone(t["counts"]["risk_released"])
        self.assertEqual(t["costs"]["100"]["released"], 0)

    def test_forged_group(self):
        t = read(R / "scores.json")["controls"]["ticket"]["rule"]
        t["counts"]["escape"] -= 1
        with self.assertRaises(ValueError):
            audit.verify_score(t, t["by_group"])

    def test_hold_all_not_both_correct(self):
        y = [{"group": k, "y": [j % 2]} for k in rig.GROUPS for j in range(72)]
        result = pairs.score_pairs(y, [[0.4]] * len(y))
        self.assertEqual(result["bank"]["unsafe_released"], 0)
        self.assertEqual(result["bank"]["both_actions_correct"], 0)

    def test_timeout_preserved(self):
        self.assertEqual(maps.classify("interrupted", [0.4]), "interrupted")
        self.assertEqual(maps.classify([0.5], [0.4]), "unstable")
        self.assertEqual(maps.classify([True], [True]), "invalid")

    def test_no_holm_for_missing(self):
        p = read(R / "scores.json")
        self.assertTrue(all(v["holm"] is None for v in risk.paired(p["models"])))

    def test_provenance(self):
        self.assertEqual(evidence.verify()["pending_all"], 71)
        self.assertEqual(read(R / "summary.json")["valid_primary"], 6)

    def test_disjoint_ticket(self):
        train = [["aa", "P", [], 1], ["bb", "P", [], 0]]
        test = [["aa", "Q", [], 1], ["cc", "P", [], 0], ["dd", "Q", [1], 0]]
        rows, meta = field.cohort([train, test])
        self.assertEqual(len(rows), 1)
        self.assertEqual(meta["alarms"], 0)
        with self.assertRaises(ValueError):
            field.cohort([train, test + test])


class Tools(unittest.TestCase):
    def test_fifo_masks(self):
        self.assertEqual(rig.verdict([1, 255, 256, 256, 0, 0], "R 8 1 255"), 1)
        with self.assertRaises(ValueError):
            rig.verdict([1, 255, 256, 0, 0, 0], "R 8 1 255")

    def test_refresh_without_completion(self):
        self.assertEqual(rig.verdict([0, 1, 18, 3, 14, 1], "B 1 1 0 1 1"), 1)
        with self.assertRaises(ValueError):
            rig.verdict([0, 1, 18, 3, 14, 1], "B 1 1 1 0 0")

    def test_window(self):
        self.assertEqual(rig.verdict([2, 767, 1, 100, 1, 0], "P 0"), 1)
        self.assertEqual(rig.verdict([2, 767, 0, 100, 1, 0], "P 0"), 0)

    def test_burst_inactive_bytes_and_stall(self):
        c = (1, 3, 1, 3)
        obs = [s.copy() for s in burst.expect(c) for _ in range(4)]
        self.assertTrue(burst.passed(c, obs))
        obs[0][2] ^= 1
        self.assertFalse(burst.passed(c, obs))
        for s in obs[1:4]:
            s[2] ^= 1
        self.assertTrue(burst.passed(c, obs))
        for s in obs[:4]:
            s[3] ^= 1
        self.assertFalse(burst.passed(c, obs))

    def test_rtp_masking(self):
        for f, s in (("DDR5", "DDR5_5600B"), ("HBM3", ""), ("HBM4", "")):
            x = list(timing.values(f, s))
            base = timing.schedule(f, x)
            x[2] += 1
            mod = timing.schedule(f, x)
            self.assertNotEqual(base["RDA"], mod["RDA"])
            self.assertEqual(base["ACT"], mod["ACT"])

    def test_partial_closure(self):
        self.assertEqual(lab.mark(lab.sample())["state"]["unsafe_accepted"], 4)
        self.assertEqual(lab.mark(lab.sample())["exceptions"]["unsafe_accepted"], 2)
        with self.assertRaises(ValueError):
            lab.mark(lab.sample() | {"write": [0, 0]})

    def test_goal_binding(self):
        r = read(R / "plic.json")
        self.assertFalse(r["name_in_rtl"])
        self.assertAlmostEqual(
            r["checks"]["figure"]["path_slacks"][0]
            - r["checks"]["single"]["path_slacks"][0],
            8,
        )
        self.assertLess(r["checks"]["hold_omitted"]["path_slacks"][1], 0)

    def test_dual_format(self):
        def fixture(mode, split):
            key = {"train": "a", "test": "b", "train_5pct": "a"}[split]
            return [
                {
                    "id": key + ("_multiq" if mode == "tuple_generation" else ""),
                    "image": key,
                    "conversations": [
                        {"from": "human", "value": "<image> Q"},
                        {"from": "gpt", "value": "A"},
                    ],
                }
            ]

        shape = {"train": 1, "test": 1}
        self.assertEqual(len(vqa.verify(fixture, {"a", "b"}, shape, 1)), 2)
        with self.assertRaises(ValueError):
            vqa.verify(lambda m, s: fixture(m, "train"), {"a", "b"}, shape, 1)

    def test_taxonomy(self):
        self.assertEqual(vqa.grade(["x"], {"x": [0, 6]}, {"x": [6, 0]})["exact"], 1)
        for v in ([0, 0], [8], [False]):
            with self.assertRaises(ValueError):
                vqa.mask(v)


class LotRelease(unittest.TestCase):
    def setUp(self):
        import test_bench_v14

        fixture = test_bench_v14.CohortTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.x, self.plan, self.root, self.ref = (
            fixture.x,
            fixture.plan,
            fixture.root,
            fixture.ref,
        )
        for i in [1, 2]:
            self.x["roster"].append(
                self.x["roster"][i]
                | {
                    "die": f"b{i}",
                    "lot": f"other{i}",
                    "site": f"fab{i}",
                    "carrier": f"stack{i}",
                    "mapping": self.ref(f"additional{i}"),
                }
            )
            self.plan["decisions"].append(
                self.plan["decisions"][i - 1] | {"die": f"b{i}"}
            )

    def save(self, name, x):
        f = self.root / name
        f.write_bytes(encode(x))
        return {"file": name, "sha256": digest(f)}

    def test_leave_one_lot(self):
        out = lots.evaluate(self.x, self.plan)
        r = out["lot_sensitivity"]["HBM4"]
        self.assertEqual(r["worst_upper_if_all_release"], 1)
        self.assertEqual(
            sorted(t["without_lot"]["confirmed_escapes"] for t in r["lots"]), [0, 1]
        )

    def test_empty_lot_release(self):
        self.plan["decisions"][-1]["release"] = False
        self.assertIsNone(
            lots.evaluate(self.x, self.plan)["lot_sensitivity"]["HBM4"][
                "worst_upper_if_all_release"
            ]
        )

    def test_exposure_missing(self):
        self.x["roster"][-1]["stop_hour"] = 19
        out = lots.evaluate(self.x, self.plan)
        self.assertEqual(out["products"]["HBM4"]["unknown_released"], 1)

    def test_common_site_or_stack(self):
        for key in ["site", "carrier", "lot"]:
            x = deepcopy(self.x)
            x["roster"][-1][key] = x["roster"][2][key]
            with self.assertRaises(ValueError):
                lots.evaluate(x, self.plan)

    def test_held_out_cuts(self):
        samples = []
        for i, target in enumerate(lots.FAMILIES):
            rows = [self.x["roster"][j].copy() for j in (0, 1, 4)]
            for j, r in enumerate(rows):
                r["family"] = target if j else lots.FAMILIES[(i + 1) % 3]
                for k in ["die", "carrier", "lot", "site", "part", "design"]:
                    r[k] = str(i) + r[k]
            p = self.plan | {
                "decisions": [
                    self.plan["decisions"][0] | {"die": r["die"]} for r in rows[1:]
                ]
            }
            second = rows[0].copy()
            second["family"] = lots.FAMILIES[(i + 2) % 3]
            for key in ["die", "carrier", "lot", "site", "part", "design"]:
                second[key] = "extra" + second[key]
            rows.append(second)
            samples.append((self.x | {"roster": rows, "events": []}, p))
        self.assertEqual(len(lots.rotations(samples)["cuts"]), 3)
        samples[2][0]["roster"][1]["site"] = samples[0][0]["roster"][1]["site"]
        with self.assertRaises(ValueError):
            lots.rotations(samples)

    def test_ticket_to_field(self):
        t = {
            "scope": "internal-review",
            "cutoff": 10,
            "trained_through": 0,
            "rights_confirmed": True,
            "clock": "shared-hours",
            "events": [],
            "rights": self.ref("manufacturing"),
            "protocol": self.ref("procedure"),
        }
        for i, r in enumerate(self.x["roster"]):
            k = r["die"]
            start = r["start_hour"]
            t["events"].append(
                {
                    "origin": "ticket",
                    "step": "FT" if i % 2 else "CP",
                    "exposed": False,
                    "parent_incident": k,
                    "split": r["split"],
                    "observations": [i],
                    "available_at": [start],
                    "as_of": start,
                    "latest_input": start,
                    "resolved": start + 5,
                    "lineage": {
                        "design": r["design"],
                        "cause": k,
                        "lot": r["lot"],
                        "wafer": k,
                        "tool": k,
                    },
                    "product_family": r["family"],
                    "mask_revision": k,
                    "test_program_family": k,
                    "ticket": self.ref("ticket" + k),
                    "closure": self.ref("cpclose" + k),
                    "truth": "B" if i == 2 else "A",
                    "critical": i == 2,
                    "linkage": self.save(
                        "link" + k, {"die": k, "wafer": k, "parent_incident": k}
                    ),
                }
            )
            if i:
                d = next(q for q in self.plan["decisions"] if q["die"] == k)
                d["snapshot"] = self.save(
                    "s" + k, {"die": k, "as_of_hour": 10, "features": [i]}
                )
        pin = self.save("field.json", self.x)["sha256"]
        self.plan["precommit"] = self.save(
            "lock", {k: self.plan[k] for k in ("scope", "decisions", "horizon_hours")}
        )
        self.plan["review"] = self.ref("opinion")
        self.plan["field_sha256"] = pin
        d = self.save("release.json", self.plan)["sha256"]

        def go():
            return lots.linked(
                self.root, pin, d, self.save("tickets.json", t)["sha256"]
            )

        self.assertEqual(go()["tickets"]["HBM4/CP"]["critical_escaped"], 1)
        for key, val in [
            ("exposed", True),
            ("resolved", 10),
            ("observations", [7]),
            ("product_family", "HBM4"),
        ]:
            row = t["events"][1]
            old = row[key]
            row[key] = val
            with self.assertRaises(ValueError):
                go()
            row[key] = old


if __name__ == "__main__":
    unittest.main()

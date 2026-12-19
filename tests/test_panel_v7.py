import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


class Panel(unittest.TestCase):
    def setUp(self):
        from v7 import panel

        self.m = panel

    def test_counterbalance_missing_and_critical(self):
        rows = [("device", "grp", str(i), bool(i % 2)) for i in range(10)]
        pub, g = self.m.pairs(rows)
        self.assertTrue(all(set(r) == {"id", "prompt"} for r in pub))
        self.assertEqual(len({r["id"] for r in pub}), 20)
        self.assertEqual(sum(v["key"] == "A" for v in g.values()), 10)
        stats = self.m.analyze(g, {i: "A" for i in g})
        self.assertEqual((stats["calls_correct"], stats["paired_correct"]), (10, 0))
        ans = {i: x["key"] for i, x in g.items()}
        del ans[next(iter(g))]
        stats = self.m.analyze(g, ans)
        self.assertEqual(
            (stats["assigned"], stats["paired_correct"], stats["missing"]), (10, 9, 1)
        )

    def test_holm_and_cluster(self):
        self.assertEqual(self.m.holm([0.03, 0.002, 0.05]), [0.06, 0.006, 0.06])
        self.assertEqual(self.m.paired([1] * 10, ["g"] * 10)["p"], 1.0)
        self.assertLess(self.m.paired([1] * 10, list(range(10)))["p"], 0.01)

    def test_frozen_six_way(self):
        models = {
            f: {
                "model": "pinned-" + f,
                "snapshot": "build-001",
                "region": "test",
                "wire": w,
                "price_sha256": "a" * 64,
            }
            for f, w in self.m.WIRES.items()
        }
        jobs = self.m.jobs(models, ["x", "y"])
        self.assertEqual(len(jobs), 72)
        self.assertEqual(len({r["id"] for r in jobs}), 72)
        models.pop("Google")
        with self.assertRaises(ValueError):
            self.m.jobs(models, ["x", "y"])

    def test_no_best_of_three(self):
        obs = {
            "status": "ok",
            "checks": [True] * 5,
            "seconds": 8,
            "cost": 0.2,
            "tokens": 20,
            "calls": 1,
            "snapshot": "a",
            "critical_error": False,
        }
        rows = [
            {
                "id": str(i),
                "rep": i,
                "snapshot": "a",
                "model": "m",
                "track": "fixed",
                "item": "x",
            }
            for i in range(3)
        ]
        data = {"0": {**obs, "cost": 999}, "1": obs, "2": obs}
        s = self.m.delivery(rows, data)
        self.assertEqual(
            (s["primary_pass"], s["assigned"], s["over_budget"]), (0, 1, 1)
        )
        self.assertIsNone(s["cost_per_success"])
        with self.assertRaises(ValueError):
            self.m.delivery(rows, {**data, "3": obs})
        with self.assertRaises(ValueError):
            self.m.delivery(rows, {**data, "1": {**obs, "cost": -1}})

    def test_each_public_track_semantically_balanced(self):
        g = self.m.read(self.m.P / "answers.json")
        self.assertEqual(len(g), 120)
        tracks = {r["track"] for r in g.values()}
        self.assertEqual(len(tracks), 6)
        for t in tracks:
            self.assertEqual(
                sum(r["yes"] for r in g.values() if r["track"] == t), 10, t
            )

    def test_unsigned_field_overlap_and_future(self):
        r = []
        for i in range(4):
            for j, arm in enumerate(self.m.ARMS):
                r.append(
                    {
                        "arm": arm,
                        "case": str(i),
                        "operator": f"{i}-{j}",
                        "group": str(i),
                        "opened": 11,
                        "closed": 20,
                        "seconds": 10 + j,
                        "correct": j != 3,
                        "critical_error": False,
                        "recurrence": False,
                    }
                )
        p = self.m.shadow(r, 10, ["training"])
        self.assertEqual(p["groups"], 4)
        self.assertEqual(p["arms"]["engineer"]["passed"], 4)
        self.assertFalse(p["production_authority"])
        with self.assertRaises(ValueError):
            self.m.shadow(r, 10, ["1"])
        with self.assertRaises(ValueError):
            self.m.shadow(r, 12, [])
        with self.assertRaises(ValueError):
            self.m.shadow(r[:-1], 10, [])

    def test_offline_wire_formats(self):
        results = self.m.wire_checks()
        self.assertEqual(set(results), set(self.m.WIRES))
        self.assertEqual(set(results.values()), {"A"})

    def test_preregistration_and_stratified_paired_report(self):
        conf = self.m.example_plan()
        frozen = self.m.register(conf)
        plan = frozen["plan"]
        self.assertEqual(len(plan["jobs"]), 2160)
        empty = self.m.scoreboard(plan, frozen["sha256"], {})
        self.assertEqual(empty["systems"]["fixed/OpenAI"]["status"]["missing"], 180)
        self.assertFalse(empty["comparisons"])

        def hit(r):
            return {
                "status": "ok",
                "checks": [True] * 5,
                "seconds": 8,
                "cost": 0.2,
                "tokens": 20,
                "calls": 1,
                "snapshot": r["snapshot"],
                "critical_error": False,
                "evidence_sha256": "a" * 64,
            }

        data = {r["id"]: hit(r) for r in plan["jobs"]}
        out = self.m.scoreboard(plan, frozen["sha256"], data)
        self.assertEqual(len(out["comparisons"]), 180)
        self.assertTrue(all(r["p"] == 1 for r in out["comparisons"]))
        self.assertEqual(out["systems"]["fixed/OpenAI"]["stable_success"], 60)
        self.assertFalse(out["rankable"])
        data[plan["jobs"][0]["id"]]["snapshot"] = "changed"
        with self.assertRaises(ValueError):
            self.m.scoreboard(plan, frozen["sha256"], data)
        plan["items"].pop()
        with self.assertRaises(ValueError):
            self.m.scoreboard(plan, frozen["sha256"], {})

    def test_trial_identity_binds_protocol_materials_and_evidence(self):
        from copy import deepcopy

        cfg = self.m.example_plan()
        frozen = self.m.register(cfg)
        ids = {r["id"] for r in frozen["plan"]["jobs"]}
        for key in ("events", "fixed_harness", "documents", "network"):
            changed = deepcopy(cfg)
            if key == "events":
                next(iter(changed[key].values()))["artifact"] = "5" * 64
            elif key == "network":
                changed[key] = "restricted"
            else:
                changed[key] = "6" * 64
            alt = self.m.register(changed)
            self.assertTrue(ids.isdisjoint(r["id"] for r in alt["plan"]["jobs"]))
        cfg["documents"] = "7" * 64
        self.assertNotEqual(frozen["plan"]["documents"], cfg["documents"])

    def test_evidence_files_bound_to_offline_measurements(self):
        import tempfile

        from v6.seal import encode, sha

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = self.m.example_plan()
            base = self.m.register(cfg)
            plan = base["plan"]
            row = plan["jobs"][0]
            record = {
                "status": "ok",
                "snapshot": row["snapshot"],
                "checks": [True] * 5,
                "seconds": 1,
                "cost": 1,
                "tokens": 2,
                "calls": 1,
                "critical_error": False,
            }
            artifact = encode(
                {
                    "job": row["id"],
                    "observation": record,
                    "raw_sha256": sha(b"external receipt"),
                }
            )
            (root / "event.json").write_bytes(artifact)
            (root / (sha(b"external receipt") + ".raw")).write_bytes(
                b"external receipt"
            )
            data = {
                row["id"]: {
                    **record,
                    "evidence_sha256": sha(artifact),
                    "file": "event.json",
                }
            }
            result = self.m.scoreboard(plan, base["sha256"], data, root)
            self.assertEqual(result["receipts_checked"], 1)
            self.assertFalse(result["complete"])
            (root / (sha(b"external receipt") + ".raw")).write_bytes(b"different")
            with self.assertRaises(ValueError):
                self.m.scoreboard(plan, base["sha256"], data, root)
            (root / (sha(b"external receipt") + ".raw")).write_bytes(
                b"external receipt"
            )
            for invalid in (
                b"wrong",
                encode(
                    {
                        "job": row["id"],
                        "observation": {**record, "calls": 999},
                        "raw_sha256": sha(b"external receipt"),
                    }
                ),
            ):
                (root / "event.json").write_bytes(invalid)
                if invalid != b"wrong":
                    data[row["id"]]["evidence_sha256"] = sha(invalid)
                with self.assertRaises(ValueError):
                    self.m.scoreboard(plan, base["sha256"], data, root)

    def test_forward_validation_keeps_ties_and_loss_bounds(self):
        m = self.m
        cfg = m.example_plan()
        i = next(iter(cfg["events"]))
        cfg["events"] = {i: cfg["events"][i]}
        plan = m.register(cfg)["plan"]
        obs = {}
        for job in plan["jobs"]:
            obs[job["id"]] = {
                "status": "ok",
                "snapshot": job["snapshot"],
                "checks": [job["model"] == "Google"] * 5,
                "seconds": 1,
                "cost": 1,
                "tokens": 4,
                "calls": 1,
                "critical_error": False,
                "evidence_sha256": "f" * 64,
            }
        offline = m.scoreboard(plan, m.digest(plan), obs)
        spec = m.forecast(plan, offline, 100)
        rows = []
        for k in ("a", "b"):
            for job in plan["jobs"]:
                if job["rep"]:
                    continue
                rows.append(
                    {
                        "case": k,
                        "group": "future-" + k,
                        "opened": 110,
                        "closed": 210,
                        "domain": cfg["events"][i]["domain"],
                        "track": job["track"],
                        "model": job["model"],
                        "config": job["config"],
                        "correct": job["model"] != "Google",
                        "critical_error": False,
                        "recurrence": False,
                    }
                )
        report = m.validate_forward(spec, m.digest(spec), rows)
        self.assertFalse(report["production_authority"])
        self.assertEqual(len(report["domains"]), 2)
        key = next(iter(report["domains"]))
        group = report["domains"][key]
        self.assertEqual(
            (group["reversed"], group["tied_offline"], group["concordant"]), (5, 10, 0)
        )
        self.assertEqual(group["mean_absolute_gap"], 1)
        with self.assertRaises(ValueError):
            m.validate_forward(spec, m.digest(spec), rows[:-1])
        for drift in (
            {"opened": 90},
            {"group": cfg["events"][i]["cluster"]},
            {"config": "a" * 64},
        ):
            with self.assertRaises(ValueError):
                m.validate_forward(
                    spec, m.digest(spec), [dict(rows[0], **drift), *rows[1:]]
                )
        with self.assertRaises(ValueError):
            m.validate_forward(spec, "3" * 64, rows)
        for row in rows:
            if row["model"] == "Google":
                row.update(
                    closed=None, correct=None, recurrence=None, critical_error=None
                )
        group = m.validate_forward(spec, m.digest(spec), rows)["domains"][key]
        self.assertEqual((group["unresolved"], group["reversed"]), (5, 0))
        self.assertIsNone(group["mean_absolute_gap"])

"""Fast regression tests for the public engineering protocol. No network."""

import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v3 import sim, bridge, fab, native, engine, dpb, swe, compare, sources


class Protocol(unittest.TestCase):
    def test_published(self):
        r = engine.validate()
        self.assertEqual(len(r["items"]), 28)
        self.assertEqual(
            [sum(t[k] for t in r["items"]) for k in ("first", "passed")], [25, 26]
        )
        self.assertEqual(len(list(bridge.origin_cards())), 20)
        self.assertFalse(
            any(r["eligible_for_benchmark_gold"] for r in bridge.crosswalk())
        )

    def test_no_relabel(self):
        r = engine.validate()
        r["dataset"] = "other"
        with self.assertRaises(ValueError):
            list(bridge.engineering(r))

    def test_wrong_key(self):
        r = engine.validate()
        r["items"][0]["id"] = r["items"][1]["id"]
        with self.assertRaises(ValueError):
            list(bridge.engineering(r))

    def test_registries(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "copy"
            self.assertEqual(dpb.integrate(p)["passed"], 71)
            self.assertFalse(
                engine.read(p / "evalforge/suite-manifest.json")["profiles"][
                    "official-320"
                ]["leaderboard_eligible"]
            )
            with self.assertRaises(ValueError):
                dpb.integrate(p)

    def test_source_coverage(self):
        self.assertEqual(
            [
                len(native.index(k))
                for k in ["siliconbench", "iclayout", "semiconductor_agent"]
            ],
            [94, 92, 197],
        )
        self.assertEqual(sum(x["core"] for x in native.index("iclayout")), 21)
        self.assertEqual(
            len(list(sources.records("runtime"))) - len(list(sources.records("all"))), 2
        )

    def test_micius(self):
        rows = [
            dict(
                case_id=x["id"], task_id=x["task_id"], status="verified", outcome="pass"
            )
            for x in native.index("semiconductor_agent")
        ]
        raw = {
            "benchmark": "Semiconductor Agent",
            "tasks": 197,
            "pass": 197,
            "fail": 0,
            "results": rows,
            "verification_error": 0,
            "unverified": 0,
        }
        self.assertEqual(native.mi_results(raw)["mean_fraction"], 1)
        raw.update({"pass": 196, "fail": 1})
        rows[-1].update(status="not_verifiable", outcome="fail")
        self.assertAlmostEqual(native.mi_results(raw)["mean_fraction"], 196 / 197)
        raw.update(fail=0, verification_error=1)
        rows[-1].update(status="verification_error", outcome=None)
        self.assertIsNone(native.mi_results(raw)["mean_fraction"])
        with self.assertRaises(ValueError):
            bridge.imported(native.mi_results(raw), "x", "pilot")
        rows[-1] = rows[0]
        with self.assertRaises(ValueError):
            native.mi_results(raw)

    def test_silicon(self):
        x = next(t for t in engine.validate()["items"] if t["suite"] == "silicon")[
            "detail"
        ]["native"]["submission"]
        r = dict(mode="candidate", results=[x], total_tasks=1)
        out = native.si_results(r)
        self.assertEqual(out["observed"], 1)
        self.assertIsNone(out["mean_fraction"])
        x["seed_results"].pop()
        with self.assertRaises(ValueError):
            native.si_results(r)
        r["mode"] = "oracle"
        with self.assertRaises(ValueError):
            native.si_results(r)

    def test_fab(self):
        def lot(chamber="A", post=104, raw=20, ref=None):
            return dict(
                chamber=chamber,
                product="X",
                tester="T",
                pre=100,
                post=post,
                raw=[raw] * 3,
                ref=ref or [],
            )

        self.assertEqual(
            fab.label([lot(), lot(post=105), lot()]),
            dict(actions=["RECHECK"] * 3, recalibrate=["T"]),
        )
        self.assertEqual(
            fab.label([lot(), lot("B"), lot()])["actions"], ["RECHECK"] * 3
        )
        self.assertEqual(
            fab.label([lot(), lot(), lot(post=None)])["actions"], ["CONTAIN"] * 3
        )
        self.assertEqual(
            fab.label([lot(post=None, ref=[1, None, 2, 3])]),
            dict(actions=["RELEASE"], recalibrate=["T"]),
        )
        self.assertEqual(fab.label([lot(raw=26)])["actions"], ["HOLD"])
        self.assertFalse(any(t["passed"] for t in fab.grade("A", {}).values()))

    def test_probe(self):
        self.assertFalse(sim.valid([[True, 0, 0, 0, 0]], 32))
        self.assertFalse(sim.valid([[1, 0, 0, 0, 0]] * 15, 14))
        self.assertFalse(sim.grade("rtl", "module queue; $finish; endmodule")["passed"])
        self.assertFalse(sim.grade("dv", [])["passed"])

    def test_swe(self):
        case = swe.cases()[0]
        with tempfile.TemporaryDirectory() as d:
            for x in ("/etc/passwd", "../outside.py", "tests/test_a.py"):
                with self.assertRaises(ValueError):
                    swe.patch(Path(d), case, {x: []})

    def test_sealed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.json"
            obj = dict(
                model="local",
                protocol="sealed-1",
                suite="team",
                revision="1" * 64,
                rows=[
                    dict(
                        id="2" * 64,
                        source_family="3" * 64,
                        judge="simulation",
                        passed=True,
                        evidence_sha256="4" * 64,
                    )
                ],
            )
            engine.save(p, obj)
            self.assertEqual(bridge.sealed(p)["source"], "local-only")
            obj["rows"][0].update(raw="not permitted")
            engine.save(p, obj)
            with self.assertRaises(ValueError):
                bridge.sealed(p)

    def test_clusters(self):
        self.assertEqual(compare.repo_test([(1, 1), (1, -1)]), 1.0)
        self.assertEqual(compare.repo_test([(1, 1)] * 3), 0.25)
        for value in [None, True, float("nan"), 1.01, -0.01]:
            with self.assertRaises(ValueError):
                bridge.card("model", "p", "s", {"id": value}, "v", "source")

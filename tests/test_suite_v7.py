import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


class Suite(unittest.TestCase):
    def setUp(self):
        import bench7

        self.s = bench7

    def test_public_ddr_no_labels_and_decision_accounting(self):
        prompts = self.s.export("ddr")
        self.assertEqual(len(prompts), 128)
        self.assertTrue(
            all(
                set(p) == {"speed", "width", "prefix", "query", "ticks"}
                for p in prompts.values()
            )
        )
        r = self.s.grade("ddr", {k: [True] * 3 for k in prompts})
        self.assertEqual((r["unsafe"], r["passed"]), (144, 16))

    def test_dream_fails_closed(self):
        self.assertEqual(self.s.grade("dream", {})["missing"], 16)
        r = self.s.grade("dream", {str(i): "infeasible" for i in range(16)})
        self.assertGreater(r["passed"], 0)
        self.assertLess(r["passed"], 16)

    def test_frozen_panel_and_tools(self):
        pub = self.s.export("pilot")
        self.assertEqual(len(pub), 120)
        r = self.s.grade("pilot", {k: "A" for k in pub})
        self.assertEqual(r["paired_correct"], 0)
        self.assertEqual(
            self.s.grade("timing-certificate", {"minimum": 31, "feasible": False})[
                "passed"
            ],
            True,
        )
        self.assertEqual(
            self.s.grade("timing-certificate", {"minimum": 31, "feasible": True})[
                "passed"
            ],
            False,
        )

    def test_latency_units_are_separate(self):
        pub = self.s.export("latency")
        self.assertEqual(len(pub), 8)
        self.assertEqual({r["unit"] for r in pub.values()}, {"cycles", "ps"})
        with self.assertRaises(ValueError):
            self.s.grade("latency", {})

    def test_no_duplicate_keys(self):
        with self.assertRaises(ValueError):
            self.s.parse('{"a":"x","a":"b"}')

    def test_proof_requires_complete_search_and_no_file_drift(self):
        from v7 import verify

        trace = self.s.read(Path("results/v7/sweep.json"))["trace"]
        self.assertEqual(verify.grid(trace), 31)
        with self.assertRaises(ValueError):
            verify.grid(trace[:-1])
        with self.assertRaises(ValueError):
            verify.grid(trace[:-1] + [trace[0]])
        with self.assertRaises(ValueError):
            verify.grid([{**trace[0], "hold": 999}] + trace[1:])

    def test_new_public_slices_and_replay_guard(self):
        from v7 import verify

        self.assertEqual(self.s.grade("drampy", self.s.priority.model())["mistakes"], 0)
        bad = {"timed": {"rc": 1, "log_sha256": "z"}}
        self.assertNotEqual(
            verify.stable(bad), verify.stable({"timed": {"rc": 0, "log_sha256": "z"}})
        )
        self.assertEqual(
            verify.stable(bad),
            verify.stable({"timed": {"rc": 1, "log_sha256": "another"}}),
        )
        m = self.s.export("micius")
        self.assertEqual(len(m["rows"]), 9)
        self.assertNotIn("bracket", m["rows"][0])
        self.assertEqual(self.s.grade("circuits", {})["missing"], 12)

    def test_public_catalog_requires_all_updated_receipts(self):
        from v7 import report

        rows = report.catalog()
        self.assertEqual(len(rows), 129)
        self.assertEqual(sum(bool(r["result"]) for r in rows), 13)
        for field, value in (
            ("result", ""),
            ("result", "results/v7/sim.json"),
            ("id", "B001"),
        ):
            broken = [dict(r) for r in rows]
            next(r for r in broken if r["id"] == "B119")[field] = value
            with self.assertRaises(ValueError):
                report.check(broken)

    def test_report_matches_frozen_data(self):
        from v7 import report

        self.assertEqual(report.render(), Path("web/v7.html").read_text())

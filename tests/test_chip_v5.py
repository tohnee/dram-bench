"""Network-free audit checks. EDA replay is a separate explicitly invoked run."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v5 import chip


def evidence(rows, extra=""):
    return chip.audit_board(
        "window.BACB_LEADERBOARD=[" + rows + "];" + extra,
        "hidden VIP, routability, hold timing, and DRC",
        "all 20 tasks with OpenCode, 72-hour limit per task, mean over the 20 tasks, passes functional verification and produces a clean GDS",
    )


ROW = '{model:"A",score:.5,passed:1,cost:42,est:!0}'
LOG = (
    """CHECKED=32768 ERRORS=0
CHECKED=32768 ERRORS=11200
CHECKED=32768 ERRORS=0
Chip area for module 'bank_pick': 10.0
1.0 slack (MET)
-0.1 slack (VIOLATED)
OpenROAD example
Total cells: 20
Number of violations = 0
ROUTE_DONE 1
 0 drc.rpt
Placed 10 filler instances.
GDS_MASTERS=12 REGIONS=3
GDS_MASTERS=14 REGIONS=3
MARKERS=["unfilled",1,["WELL.4"]]
MARKERS=["control",0,[]]
MARKERS=["negative",1,["METAL1.1"]]
"""
    + "FEOL checks BEOL checks Off-grid checks ANTENNA checks\n" * 3
)


class ChipAudit(unittest.TestCase):
    def test_external_only(self):
        a = evidence(ROW)
        self.assertEqual(a["estimated_cost_rows"], 1)
        self.assertEqual(a["official_tasks_run"], 0)
        self.assertIsNone(a["official_score"])
        self.assertFalse(a["per_task_results_available"])

    def test_mutated_evidence(self):
        for bad in [
            ROW + "," + ROW,
            ROW.replace("passed:1", "passed:0"),
            ROW.replace("passed:1", "passed:21"),
            ROW.replace("score:.5", "score:5.4"),
            ROW.replace("42", "alert(1)"),
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evidence(bad)
        with self.assertRaises(ValueError):
            evidence(ROW, "alert(1)")

    def test_arbiter_domain(self):
        for v in range(1 << 15):
            if v >> 14:
                self.assertEqual(chip.reference(v), 0)
                continue
            req = v >> 8 & 15
            ready = v >> 4 & 15
            rr = v >> 12
            order = [1 << ((rr + i) % 4) for i in range(4)]
            valid = [b for b in order if req & ready & b]
            prefer = [b for b in valid if v & b]
            self.assertEqual(chip.reference(v), (prefer or valid or [0])[0])

    def test_no_route_only_credit(self):
        ok = chip.parse_flow(LOG)
        self.assertFalse(ok["production_signoff"])
        self.assertIsNone(ok["score"])
        for old, new in [
            ("ROUTE_DONE 1", "ROUTE_DONE 0"),
            ("11200", "0"),
            ("32768", "2048"),
            ("VIOLATED", "MET"),
            ("WELL.4", ""),
            ('"control",0,[]', '"control",1,["WELL.4"]'),
            ("METAL1.1", "WELL.4"),
            ("ANTENNA checks", ""),
            ("drc.rpt", "no-report"),
        ]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                chip.parse_flow(LOG.replace(old, new))

    def test_published_results_bind_inputs(self):
        data = json.loads(chip.RESULT.read_text())
        self.assertEqual(data["lock_sha256"], chip.sha(chip.LOCK))
        self.assertEqual(data["script_sha256"], chip.sha(Path(chip.__file__)))
        self.assertIsNone(data["build_a_chip_bench"]["official_score"])
        self.assertIsNone(data["separate_open_control"]["model_id"])
        self.assertEqual(
            data["separate_open_control"]["independent_klayout_drc"]["control"][
                "count"
            ],
            0,
        )


if __name__ == "__main__":
    unittest.main()

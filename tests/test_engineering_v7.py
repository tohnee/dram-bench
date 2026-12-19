import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


class Engineering(unittest.TestCase):
    def setUp(self):
        from v7 import engineering

        self.m = engineering

    def test_fail_closed_pass_marker(self):
        for rc, msg in [
            (1, "TB_PASS"),
            (0, "TB_FAIL: wrong\nTB_PASS"),
            (0, "fakeTB_PASS"),
            (0, "TB_PASS\nTB_PASS"),
        ]:
            self.assertFalse(self.m.verdict(2420, rc, msg))
        self.assertTrue(self.m.verdict(2420, 0, "TB_PASS\n- simulation done"))

    def test_empty_hwe_submission_cannot_select_reference(self):
        from unittest.mock import patch

        with patch.object(
            self.m,
            "hwe_source",
            side_effect=AssertionError("invalid input reached simulator"),
        ):
            for invalid in (None, {}, [], False):
                with self.assertRaises(ValueError):
                    self.m.hardware(907, invalid)

    def test_change_width_moves_data_and_expected(self):
        moved = self.m.widen("logic [7:0] wdata; .Width(8) if (data!==8'hA5) fail();")
        self.assertIn("16'hC9A5", moved)
        self.assertIn("[15:0]", moved)

    def test_chain_first_failure_and_handoff(self):
        self.assertFalse(self.m.chain([True, False, True], True))
        self.assertFalse(self.m.chain([True, True, True], False))
        self.assertFalse(self.m.chain([], True))
        self.assertTrue(self.m.chain([True] * 3, True))

    def test_invalid_physical_answer(self):
        for bad in ([[True, 1, 4]] * 3, [[1, 1, 1]] * 2, [[1, "exit", 4]] * 3):
            self.assertFalse(self.m.timing(bad)["passed"])

    def test_no_future_edits(self):
        with self.assertRaises(ValueError):
            self.m.validate_patch(2420, {"../tb.sv": "ok"})
        from unittest.mock import patch

        with patch.object(self.m, "asset") as asset:
            with self.assertRaises(ValueError):
                self.m.validate_patch(
                    2420,
                    {self.m.FIFO: 'module x; initial $display("TB_PASS"); endmodule'},
                )
            asset.assert_not_called()
            asset.return_value.read_text.return_value = "module x; endmodule"
            with self.assertRaises(ValueError):
                self.m.validate_patch(
                    2420, {self.m.FIFO: "module x; initial $finish; endmodule"}
                )
            self.m.validate_patch(2420, {self.m.FIFO: "module x; wire a; endmodule"})

    def test_feasibility_cannot_relax_frozen_profile(self):
        self.assertEqual(
            self.m.certificate(
                [
                    {"path": i, "cells": [1, 2, 8], "hold": 0, "setup": 1}
                    for i in range(3)
                ],
                28,
            )["minimum"],
            33,
        )
        with self.assertRaises(ValueError):
            self.m.certificate([], 32)

    def test_incremental_agent_cannot_exceed_four_calls(self):
        bad = {"cells": [], "offsets": []}
        lines = iter(['{"cells":[],"offsets":[]}'] * 6)
        states = list(self.m.session(lines))
        self.assertEqual(len(states), 4)
        self.assertFalse(states[-1]["delivered"])
        self.assertEqual(next(lines), '{"cells":[],"offsets":[]}')
        self.assertEqual(states[-1]["history"][0]["input"], bad)

    def test_changed_frequency_and_handoff_integrity(self):
        self.assertIn("133e6", self.m.shifted('(125e6, "1:4")'))
        with self.assertRaises(ValueError):
            self.m.shifted("missing target")
        with self.assertRaises(ValueError):
            self.m.changes({"../judge.py": "print(1)"}, {"litedram/init.py"})

    def test_worker_survives_publication_race(self):
        from v7 import recovery

        result = recovery.run()
        self.assertEqual(result["concurrent_commits"], 1)
        self.assertEqual(result["competing_writers"], 4)
        self.assertEqual(result["verified_versions"], 3)

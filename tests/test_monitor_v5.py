"""No simulators needed for the default control checks. Enable native replay separately."""

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v5 import monitor as m

RECORD = m.ROOT / "results/v5/monitor.json"


class Monitor(unittest.TestCase):
    def test_hand_probes_and_thresholds(self):
        for ck, limits in m.LIMITS.items():
            self.assertEqual(limits[-1], 24500 // ck)
            for (n, ps), ticks in zip(
                [(3, 3100), (2, 2300), (4, 5300), (2, 1800), (7, 7300), (3, 4200)],
                limits[:-1],
                strict=True,
            ):
                self.assertEqual(ticks, max(n, -(-ps // ck)))
            cases = list(m.directed(ck))
            self.assertEqual(len(cases), 41)
            for name, events, mask in cases:
                seq = [m.RESET] + [events.get(i, 0) for i in range(1, max(events) + 1)]
                self.assertEqual(m.expected(seq, ck)[-1], mask, (name, ck))

    def test_clock_boundary_and_no_rejected_effect(self):
        s = [m.RESET, m.ACT, m.RD, m.RD, m.RD, m.RD]
        self.assertEqual(m.expected(s, 750), [0, 0, 4, 4, 4, 0])
        self.assertEqual(m.expected(s, 1250), [0, 0, 4, 0, 0, 0])
        # Unaccepted ACT must not open bank 1, or restart the gap for bank 2.
        self.assertEqual(
            m.expected([m.RESET, m.ACT, m.ACT + 1, m.RD + 1, m.ACT + 2], 750),
            [0, 0, 16, 1, 0],
        )
        self.assertEqual(
            m.expected([m.RESET, m.ACT, 0, 0, m.ACT + 1, m.ACT], 750)[-1], 49
        )

    def test_debt_window_and_reset(self):
        z = [m.RESET] + [m.NOP] * 63
        self.assertEqual(m.expected(z + [m.REF], 750)[-1], 0)
        self.assertEqual(
            m.expected(z + [m.ACT, m.RD, m.REF, m.RESET + 1, m.RD], 750)[-5:],
            [256, 260, 257, 0, 1],
        )
        self.assertEqual(
            m.expected(z + [m.NOP] * 32 + [m.REF, m.ACT, m.RESET], 750)[-3:],
            [256, 320, 0],
        )
        for invalid in ([], [0], [32, 20], [32, 52], [32, False], [32] + [0] * 4097):
            with self.assertRaises(ValueError):
                m.expected(invalid, 750)

    def test_relabel_and_no_cross_reset(self):
        stream = m.vectors(435)
        self.assertNotEqual(stream, m.vectors(m.SEED))
        for ck in m.CLOCKS:
            answers = m.expected(stream, ck)
            self.assertEqual(answers, m.expected([v ^ 3 for v in stream], ck))
            self.assertEqual(
                answers, m.expected([m.RESET, m.ACT, m.RD] + stream, ck)[3:]
            )
        for seed in [-1, 2**64, True]:
            with self.assertRaises(ValueError):
                m.vectors(seed)

    def test_simulator_response_is_strict(self):
        line = "E 0 000000000 000001100\n"
        ok = line + "END 1\n"
        self.assertEqual(m.parse(ok, 1), {750: [0], 1250: [12]})
        for txt in [
            "",
            ok.replace("110", "x10"),
            ok.replace("110", "z10"),
            ok.replace("110", "10"),
            line,
            ok + line,
            ok.replace("E 0", "E 1"),
            "ok\n" + ok,
        ]:
            with self.assertRaises(ValueError):
                m.parse(txt, 1)

    def test_submission_screening(self):
        ref = (m.BASE / "reference.sv").read_text()
        m.validate(ref)
        m.validate(ref + "// 仅注释 $finish\n")
        for inject in [
            "$finish;",
            "force x = 1;",
            "initial x=1;",
            "x=a.b;",
            "x=#1 0;",
            "module other; endmodule",
            chr(96) + "include foo",
        ]:
            with self.assertRaises(ValueError):
                m.validate(ref.replace("endmodule", inject + "\nendmodule"))

    def test_control_provenance(self):
        saved = json.loads(RECORD.read_text())
        self.assertEqual(saved["task_sha256"], m.digest(m.TASK.read_bytes()))
        seq = m.vectors(saved["seed"])
        self.assertEqual(saved["stimulus_sha256"], m.digest(bytes(seq)))
        self.assertEqual(saved["edges_per_clock"], len(seq))
        self.assertEqual(saved["checks"], 14992)
        self.assertEqual(saved["hand_witnesses"], 82)
        self.assertIsNone(saved["model_score"])
        self.assertIsNone(saved["official_clause_coverage"])
        self.assertFalse(saved["eligible_for_benchmark_gold"])
        self.assertTrue(saved["reference"]["passed"])
        ref = (m.BASE / "reference.sv").read_text()
        self.assertEqual(saved["reference"]["sha256"], m.digest(ref.encode()))
        self.assertEqual(set(saved["mutants"]), set(m.MUTATIONS))
        self.assertEqual(saved["mutants_killed"], 13)
        gold = {ck: m.expected(seq, ck) for ck in m.CLOCKS}
        for ck, rows in gold.items():
            cov = saved["coverage"][str(ck)]
            self.assertEqual(
                cov["bit_hits"], [sum(bool(v & 1 << i) for v in rows) for i in range(9)]
            )
            self.assertEqual(cov["multi_bit"], sum(v.bit_count() > 1 for v in rows))
        for label, row in saved["mutants"].items():
            self.assertEqual(
                row["sha256"], m.digest(ref.replace(*m.MUTATIONS[label]).encode())
            )
            self.assertFalse(row["passed"])
            self.assertGreater(row["mismatches"], 0)
            point = row["first"]
            self.assertEqual(point["expected"], gold[point["ck_ps"]][point["edge"]])
            self.assertNotEqual(point["observed"], point["expected"])

    @unittest.skipUnless(
        os.environ.get("DRAM_V5_NATIVE") == "1", "needs v3 tools and bubblewrap"
    )
    def test_physical_runner(self):
        self.assertEqual(m.suite(), json.loads(RECORD.read_text()))
        source = (m.BASE / "reference.sv").read_bytes()
        self.assertTrue(m.suite(765, candidate=source)["submission"]["passed"])
        unknown = source.replace(b"faults <= m;", b"faults <= 9'bx;")
        self.assertFalse(m.suite(candidate=unknown)["submission"]["passed"])
        zero = source.replace(b"faults <= m;", b"faults <= 0;")
        self.assertGreater(m.suite(candidate=zero)["submission"]["mismatches"], 0)

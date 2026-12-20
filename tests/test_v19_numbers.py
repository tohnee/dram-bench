"""Historical numeric errata, tested through the real entrypoints."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from export import jobs
from judge import grade, matches

Q = {r["id"][4:7]: r for r in jobs("dram72") if r["capability"] == "Q"}


def answer(i, text):
    return grade(Q[i], {"finish": "stop", "output": '{"answer":' + text + "}"})


class ExactNumeric(unittest.TestCase):
    def test_visible_question_only(self):
        self.assertEqual(len(Q), 12)
        for i, want in enumerate(
            [
                92.16,
                2097152,
                0.552620,
                8,
                -0.6055,
                0.8102,
                89.3855,
                73.671876,
                8.861475,
                131072,
                34,
                56.5,
            ]
        ):
            with self.subTest(i=i):
                k = f"d{i:02}"
                self.assertEqual(Q[k]["gold"], want)
                self.assertEqual(answer(k, str(want)), "pass")

    def test_wrong_neighbours(self):
        for i, s in [
            ("d01", "2097153"),
            ("d01", "2097154"),
            ("d09", "131072.1"),
            ("d10", "34.00001"),
            ("d05", "0.8101"),
            ("d08", "8.861477"),
            ("d08", "8.861485"),
            ("d03", "8.000001"),
            ("d01", "2097152.000000000001"),
            ("d05", "0.81020000000000000001"),
        ]:
            with self.subTest(i=i, s=s):
                self.assertNotEqual(answer(i, s), "pass")
        self.assertEqual(answer("d02", "0.552620"), "pass")
        self.assertFalse(matches(Q["d08"], 8.861477))

    def test_schema(self):
        for s in ("true", "{}", "1e9999", '"34"', "NaN", '34,"answer":34', "34.0"):
            self.assertNotEqual(answer("d10", s), "pass")
        self.assertEqual(answer("d10", "34"), "pass")

    def test_archived_first_answers(self):
        rows = {
            r["id"]: r["output"]
            for r in map(
                json.loads,
                Path("results/v2/answers/dram72.jsonl").read_text().splitlines(),
            )
        }
        self.assertEqual(
            [grade(x, {"finish": "stop", "output": rows[x["id"]]}) for x in Q.values()],
            ["pass"] * 12,
        )

    def test_old_pins_recoverable(self):
        from v19.integrity import restore

        self.assertEqual(len(restore()), 4)

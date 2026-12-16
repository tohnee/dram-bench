import base64
import json
import math
import pickle
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dispatch
from export import jobs, prompts, root
from external import harvest, normalize
from extra_track import literal
from fab import datasets, oracle
from layout import raster, rect
from repairs import edits
from score import pairs


class PublicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = jobs("semi3899")

    def test_semi(self):
        self.assertEqual(len(self.rows), 3899)
        self.assertEqual(len(set(t["family"] for t in self.rows)), 45)
        self.assertEqual(len(set(t["prompt"] for t in self.rows)), 3899)
        self.assertEqual(sum(t["rc"] is not None for t in self.rows), 35)
        for t in self.rows:
            ans = t["prompt"].split(t["gold"] + ")")[-1].split()[0]
            self.assertTrue(math.isclose(float(ans), t["value"], rel_tol=1e-5))

    def test_translation(self):
        pairs = [
            (self.rows[i], self.rows[i + 400])
            for i, x in enumerate(self.rows)
            if x["group"] == "DRAM中文"
        ]
        self.assertEqual(len(pairs), 400)
        for x, y in pairs:
            self.assertEqual(
                (x["pair"], x["value"], x["family"]),
                (y["pair"], y["value"], y["family"]),
            )

    def test_pilot_subset(self):
        from collections import Counter

        self.assertEqual(
            set(Counter(t["group"] for t in jobs("semi320")).values()), {20}
        )

    def test_no_leak(self):
        for name, n in [
            ("fab16", 16),
            ("layout158", 158),
            ("rtllm39", 39),
            ("semi320", 320),
        ]:
            rows = [json.loads(s) for s in prompts(name).splitlines()]
            self.assertTrue(all(set(r) == {"id", "prompt"} for r in rows))
            self.assertEqual(len(set(x["prompt"] for x in rows)), n)

    def test_edits(self):
        self.assertEqual(edits("abc\ndef\n", '[[1,1,"line"]]'), "line\ndef\n")
        for s in ["[]", '[[1,1,""],[1,2,"X"]]', '[[0,1,"err"]]', '[[3,4,"X"]]']:
            with self.assertRaises(ValueError):
                edits("a\nb\n", s)

    def test_literal(self):
        b = base64.b64encode(zlib.compress(pickle.dumps("[123]"))).decode()
        self.assertEqual(literal(b), [123])
        b = base64.b64encode(zlib.compress(pickle.dumps(len))).decode()
        with self.assertRaises(ValueError):
            literal(b)

    def test_fab(self):
        data = datasets()
        self.assertEqual(len(data[0]), 1567)
        self.assertEqual(sum(x[2] for x in data[0]), 104)
        self.assertEqual(oracle(0, data[0])[0][1], 62)
        self.assertTrue(all(oracle(k, d) for d in data for k in range(8)))
        self.assertEqual(
            len(json.loads((root / "results/v2/sky130.json").read_text())), 96
        )

    def test_geometry_holes(self):
        poly = [[[[0, 0], [4, 0], [4, 5], [0, 5]], [[1, 1], [2, 1], [2, 2], [1, 2]]]]
        self.assertEqual(raster(poly), rect([0, 0, 4, 5]) - {(1, 1)})
        with self.assertRaises(ValueError):
            raster([[[[0, 0], [1, 1], [1, 2], [0, 2]]]])

    def test_dupes(self):
        with self.assertRaises(ValueError):
            normalize(["A"], [("A", "pass"), ("A", "pass")])
        with self.assertRaises(ValueError):
            normalize(["A"], [("B", "pass")])

    def test_native(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)
            (f / "result.json").write_text(
                json.dumps(
                    {"task_name": "A", "verifier_result": {"rewards": {"reward": 1}}}
                )
            )
            self.assertEqual(harvest(["A", "B"], f, "harbor")["missing"], 1)
            (f / "report.json").write_text(
                json.dumps({"A": {"resolved": True}, "B": {"resolved": False}})
            )
            self.assertEqual(harvest(["A", "B"], f, "rebro")["passed"], 1)

    def test_status(self):
        for response, state in [
            (None, "missing"),
            ({"finish": "length"}, "truncated"),
            ({"error": "rate limit"}, "service_error"),
            ({"finish": "stop", "output": "x"}, "format"),
        ]:
            self.assertEqual(dispatch.v2(self.rows[0], response, "semi320", {}), state)

    def test_track_split(self):
        m = dict(source="blind-batch", cap=None, dataset_hash="d", protocol="a")
        self.assertEqual(
            pairs(
                [dict(suite="t", meta=m), dict(suite="t", meta=dict(m, protocol="b"))]
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()

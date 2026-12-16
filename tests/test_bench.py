import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import assets
import check_data
import export
import judge
import run
import score


class Integration(unittest.TestCase):
    def test_public_samples_embedded(self):
        selected = {r["id"]: r["prompt"] for r in export.jobs("sample")}
        all_items = {
            r["id"]: r["prompt"]
            for name in ("human164", "verilog155")
            for r in export.jobs(name)
        }
        self.assertEqual(len(all_items), 319)
        self.assertTrue(selected.items() <= all_items.items())
        self.assertFalse(any(k.startswith("Prob099") for k in all_items))

    def test_cross_provider_stop(self):
        import execute

        with patch("execute.execute", return_value="pass") as grader:
            for reason in ("STOP", "stop", "completed", "end_turn", "stop_sequence"):
                self.assertEqual(
                    execute.classify({}, dict(output="ok", finish=reason)), "pass"
                )
            self.assertEqual(grader.call_count, 5)
            self.assertEqual(
                execute.classify({}, dict(output="ok", finish="incomplete")),
                "truncated",
            )
            self.assertEqual(
                execute.classify({}, dict(error="HTTP_429", finish=None)),
                "service_error",
            )
            self.assertEqual(grader.call_count, 5)

    def test_workload(self):
        j = json.loads((export.root / "data/workload.json").read_text())
        paths = [name for p in j["volumes"] for name in p["paths"]]
        self.assertEqual(len(paths), 24)
        self.assertEqual(set(paths), {f["path"] for f in j["files"]})
        self.assertEqual(sum(f["rows"] for f in j["files"]), 76002)
        self.assertEqual(sum(f["size"] for f in j["files"]), 3171137897)

    def test_repair(self):
        import refresh

        self.assertEqual(refresh.patched("A1"), refresh.START)
        with self.assertRaises(ValueError):
            refresh.patched("E0")
        j = json.loads((export.root / "results/repair.json").read_text())
        self.assertEqual(refresh.extra_tb()[1], 40)
        self.assertEqual(len(j["patches"]), 16)
        self.assertEqual(
            sum(r["public_tb"] == "PASS" for r in j["patches"].values()), 4
        )
        self.assertEqual(
            [k for k, r in j["patches"].items() if r["extra"] == "PASS"], ["C2"]
        )
        for t in j["trials"]:
            self.assertEqual(t["messages"][0]["content"], refresh.SPEC)
            for a in t["attempts"]:
                self.assertEqual(a["checks"], j["patches"][a["choice"]])


class Corpus(unittest.TestCase):
    def test_snapshot(self):
        check_data.check()

    def test_expected(self):
        for suite in ["pilot", "dram72"]:
            for t in export.jobs(suite):
                with self.subTest(k=t["id"]):
                    self.assertEqual(
                        judge.grade(
                            t,
                            dict(
                                output=json.dumps({"answer": t["gold"]}), finish="stop"
                            ),
                        ),
                        "pass",
                    )
                    self.assertNotEqual(
                        judge.grade(t, dict(output='{"answer": null}', finish="stop")),
                        "pass",
                    )

    def test_controls(self):
        c = json.loads((export.root / "results/controls.json").read_text())
        self.assertEqual(len(c), 32)
        self.assertTrue(all(t == "pass" and b != "pass" for t, b in c.values()))

    def test_truncation(self):
        t = export.jobs("dram72")[0]
        self.assertEqual(judge.grade(t, None), "missing")
        self.assertEqual(
            judge.grade(
                t, dict(output=json.dumps({"answer": t["gold"]}), finish="length")
            ),
            "truncated",
        )
        for bad in [
            "{}",
            '{"answer":1,"answer":1}',
            '{"answer":1,"x":2}',
            '{"answer":NaN}',
            'prefix {"answer":1}',
            '```json\n{"answer":1}\n```',
        ]:
            self.assertEqual(judge.grade(t, dict(output=bad, finish="stop")), "format")
        self.assertFalse(judge.equal(True, 1))

    def test_expr(self):
        t = export.jobs("pilot")[0]
        for s in ["__import__('sys')", "n//d", "n<<999", "n.__class__", "1**9000"]:
            self.assertNotEqual(
                judge.grade(t, dict(output=json.dumps({"answer": s}), finish="stop")),
                "pass",
            )

    def test_sql(self):
        t = export.jobs("pilot")[8]
        for s in [
            "DROP TABLE runs",
            "SELECT * FROM sqlite_schema",
            "SELECT abs(ms) FROM runs",
            "SELECT * FROM runs",
        ]:
            self.assertNotEqual(
                judge.grade(t, dict(output=json.dumps({"answer": s}), finish="stop")),
                "pass",
            )

    def test_rtl(self):
        self.assertEqual(judge.rtl("a^b^c"), "01101001")
        self.assertNotEqual(judge.rtl("a|b|c"), "01101001")
        for bad in ["a; endmodule", "a+$time", "a**b", "a&&b"]:
            with self.assertRaises((ValueError, SyntaxError)):
                judge.expression(bad)

    def test_spice(self):
        self.assertAlmostEqual(judge.rise(1000, 1), 2.19722, places=4)
        self.assertNotAlmostEqual(judge.rise(2000, 1), 2.19722, places=2)


class Analysis(unittest.TestCase):
    def test_pair(self):
        t = {"a": dict(family="A", state="pass"), "b": dict(family="B", state="wrong")}
        self.assertEqual(score.paired(t, t)["delta_pp"], 0)
        with self.assertRaises(ValueError):
            score.paired(t, {"a": t["a"]})

    def test_wilson(self):
        self.assertEqual(score.wilson(0, 0), None)
        self.assertEqual(score.wilson(16, 0), [0, 19.36])

    def test_missing(self):
        row = json.loads(
            next((export.root / "results/predictions/pilot").glob("*.jsonl"))
            .read_text()
            .splitlines()[0]
        )
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r"
            p.write_text(json.dumps(row))
            result = score.score("pilot", p)
            self.assertEqual(sum(r["state"] == "missing" for r in result["items"]), 47)
            self.assertIn("incomplete", result["flags"])
            p.write_text((json.dumps(row) + "\n") * 2)
            with self.assertRaises(ValueError):
                score.score("pilot", p)
            with self.assertRaises(ValueError):
                score.score("dram72", p)

    def test_log_integrity(self):
        d = json.loads((export.root / "results/local.json").read_text())
        self.assertEqual(sum(len(t["items"]) for t in d["runs"]), 600)
        for r in d["runs"]:
            src = (
                export.root
                / "results/predictions"
                / r["profile"]
                / (r["meta"]["model"] + ".jsonl")
            )
            self.assertEqual(assets.sha(src), r["digest"])
            self.assertFalse(r["official"])
            self.assertEqual(r["flags"], [])
            self.assertTrue(all(g["cost"] is None for g in r["groups"].values()))


class Providers(unittest.TestCase):
    def test_wire(self):
        answers = {
            "chat": dict(
                choices=[dict(message={"content": "x"}, finish_reason="stop")]
            ),
            "responses": dict(
                status="completed",
                output=[
                    dict(type="message", content=[dict(type="output_text", text="x")])
                ],
            ),
            "anthropic": dict(
                content=[dict(type="text", text="x")], stop_reason="end_turn"
            ),
            "gemini": dict(
                candidates=[
                    dict(
                        content=dict(
                            parts=[dict(thought=True, text="ignore"), dict(text="x")]
                        ),
                        finishReason="STOP",
                    )
                ]
            ),
        }
        for w, q in answers.items():
            m = {
                "wire": w,
                "url": "https://example.invalid/v1/{model}",
                "model": "demo",
            }
            req = run.request(m, "question", 321, "fixture-secret")
            self.assertIn("321", req.data.decode())
            self.assertNotIn("fixture-secret", req.data.decode())
            self.assertEqual(run.decode(w, q)[0], "x")

    def test_url(self):
        for u in [
            "http://example.org",
            "https://u:p@example.org",
            "https://example.org?key=secret",
        ]:
            with self.assertRaises(ValueError):
                run.request(dict(model="a", url=u, wire="chat"), "q", 1, "")

    def test_budget(self):
        r = subprocess.run(
            [
                sys.executable,
                str(export.root / "tools/run.py"),
                "--execute",
                "--max-calls",
                "1",
            ],
            capture_output=True,
        )
        self.assertNotEqual(r.returncode, 0)

    def test_mock_roundtrip(self):
        from io import BytesIO

        class Client:
            def open(self, q, timeout):
                call = json.loads(q.data)
                assert set(call["messages"][0]) == {"role", "content"}
                return BytesIO(
                    json.dumps(
                        dict(
                            model="m",
                            choices=[
                                dict(
                                    message={"content": '{"answer":0}'},
                                    finish_reason="stop",
                                )
                            ],
                        )
                    ).encode()
                )

        m = dict(
            model="m",
            label="fixture",
            wire="chat",
            url="https://test.invalid",
            revision="rev",
            key_env="FAKE_API",
        )
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"FAKE_API": "do-not-save"}),
            patch("run.urllib.request.build_opener", return_value=Client()),
        ):
            path = Path(d) / "log"
            run.run(m, "pilot", 128, path, 5)
            self.assertNotIn("do-not-save", path.read_text())
            self.assertEqual(len(score.score("pilot", path)["items"]), 48)


if __name__ == "__main__":
    unittest.main()

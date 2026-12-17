import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import standard
from v4.panel import digest, read
from v5 import compliance as c
from v5 import study


class Gate(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p = Path(t.name) / "demo"
        self.frozen = c.demo(self.p)["plan_sha256"]
        self.plan = read(self.p / "plan.json")
        self.obs = read(self.p / "observations.json")

    def write(self, path, row):
        f = self.p / path
        f.write_text(json.dumps(row))
        return hashlib.sha256(f.read_bytes()).hexdigest()

    def evaluate(self):
        self.write("observations.json", self.obs)
        return c.review(self.p, self.frozen)

    def test_fixture(self):
        v = self.evaluate()
        self.assertEqual(v["passed_cells"], 2)
        self.assertFalse(
            v["jedec_certified"]
            or v["production_authorized"]
            or v["independence_verified"]
        )

    def test_missing_result(self):
        self.obs["results"].pop()
        v = self.evaluate()
        self.assertFalse(v["declared_scope_replay_complete"])
        self.assertEqual(v["missing"], [("max", "C")])

    def test_wrong_max_point(self):
        w = self.obs["results"][1]["witnesses"][0]
        ev = read(self.p / w["file"])
        ev["points"]["plus"]["accepted"] = True
        w["sha256"] = self.write(w["file"], ev)
        self.assertEqual(
            self.evaluate()["failures"], [["max", "C", "fixture1", "plus"]]
        )

    def test_wrong_unit(self):
        w = self.obs["results"][0]["witnesses"][1]
        ev = read(self.p / w["file"])
        ev["points"]["at"]["unit"] = "s"
        w["sha256"] = self.write(w["file"], ev)
        with self.assertRaisesRegex(ValueError, "boundary"):
            self.evaluate()

    def test_missing_cell(self):
        self.plan["matrix"].pop()
        self.write("plan.json", self.plan)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            c.inventory(self.p)

    def test_duplicate_observation(self):
        self.obs["results"].append(self.obs["results"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.evaluate()

    def test_invalid_exclusion(self):
        self.plan["matrix"][0].update(applies=False, approved_by="A")
        self.write("plan.json", self.plan)
        with self.assertRaisesRegex(ValueError, "exclusion"):
            c.inventory(self.p)

    def test_reused_evidence(self):
        w = self.obs["results"][0]["witnesses"]
        w[1] = w[0]
        with self.assertRaisesRegex(ValueError, "reused"):
            self.evaluate()

    def test_raw_drift(self):
        (self.p / "min-fixture1.log").write_text("changed")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.evaluate()

    def test_no_escape(self):
        self.plan["source"]["file"] = "../outside"
        (self.p.parent / "outside").write_text("x")
        self.write("plan.json", self.plan)
        with self.assertRaisesRegex(ValueError, "bad file"):
            c.inventory(self.p)

    def test_rewrite_after_freeze(self):
        self.plan["revision"] = "2"
        self.write("plan.json", self.plan)
        with self.assertRaisesRegex(ValueError, "plan drift"):
            self.evaluate()

    def test_no_unsigned_local(self):
        self.plan["type"] = "local-review"
        self.write("plan.json", self.plan)
        with self.assertRaisesRegex(ValueError, "pins"):
            c.review(self.p, digest(self.plan))

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL unavailable")
    def test_two_signers_and_tamper(self):
        def ssl(*args):
            return subprocess.check_output(
                ["openssl", *args], cwd=self.p, stderr=subprocess.DEVNULL
            )

        pins = []
        for tag in ("plan", "observations"):
            ssl("genpkey", "-algorithm", "ED25519", "-out", "key")
            ssl("pkey", "-in", "key", "-pubout", "-out", tag + ".pub")
            pins.append(
                hashlib.sha256(
                    ssl("pkey", "-in", "key", "-pubout", "-outform", "DER")
                ).hexdigest()
            )
            ssl(
                "pkeyutl",
                "-sign",
                "-rawin",
                "-inkey",
                "key",
                "-in",
                tag + ".json",
                "-out",
                tag + ".sig",
            )
        self.assertTrue(c.review(self.p, self.frozen, pins)["signatures_checked"])
        with self.assertRaises(ValueError):
            c.review(self.p, self.frozen, pins[::-1])
        self.write("observations.json", self.obs)
        with self.assertRaises(subprocess.CalledProcessError):
            c.review(self.p, self.frozen, pins)


class Audit(unittest.TestCase):
    def test_regrade(self):
        self.assertEqual(
            standard.audit()["session_pilot"],
            dict(T=[109, 109], F=[32, 32], archived_sv_pass=True),
        )

    def test_blind_batches(self):
        with tempfile.TemporaryDirectory() as d:
            study.assignment(d)
            cases = {
                c["id"]: c for m in (study.timing, study.lineage) for c in m.cases()
            }
            seen = set()
            for name, data, ids in study.batches.split():
                self.assertEqual(
                    len({cases[x]["cluster"] for x in ids.values()}), len(ids)
                )
                self.assertFalse(seen.intersection(ids.values()))
                seen.update(ids.values())
                for task in json.loads(data):
                    self.assertEqual(set(task), {"id", "prompt"})
            self.assertEqual(len(seen), 141)
            self.assertEqual(study.score(d, "missing")["results"]["T"]["missing"], 109)
            (Path(d) / "T1.json").write_text('{"x":2,"x":3}')
            with self.assertRaises(ValueError):
                study.score(d, "duplicate")

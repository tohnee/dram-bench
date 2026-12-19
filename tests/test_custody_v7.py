import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v5 import compliance
from v6.seal import digest, encode, queue, read, sha


class Custody(unittest.TestCase):
    def setUp(self):
        from v7 import custody

        self.m = custody
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.key = os.urandom(32)

        def doc(s):
            (self.d / s).write_text(s)
            return {"file": s, "sha256": sha(s.encode())}

        self.doc = doc
        self.plan = {
            "scope": "internal-review",
            "cutoff": 10,
            "trained_through": 8,
            "rights": doc("rights"),
            "protocol": doc("protocol"),
            "events": [
                {
                    "origin": "ticket",
                    "step": ["CP", "FT", "CP"][i],
                    "ticket": doc("ticket" + str(i)),
                    "closure": doc("closure" + str(i)),
                    "latest_input": 4 + i * 6,
                    "as_of": 5 + i * 6,
                    "resolved": 6 + i * 6,
                    "split": "test" if i else "dev",
                    "critical": i == 1,
                    "truth": "B" if i else "A",
                    "observations": [i, 90 + i],
                    "lineage": {
                        k: k + str(i)
                        for k in ("design", "cause", "lot", "wafer", "tool")
                    },
                    "exposed": False,
                }
                for i in range(3)
            ],
        }

    def freeze(self, p):
        return self.m.import_events(self.d, p, digest(p), self.key)

    def test_risk_and_retire(self):
        rel, c, pin = self.freeze(self.plan)
        self.assertNotIn(b"ticket", encode(rel))
        self.assertEqual(len(rel["items"]), 2)
        a, b = rel["items"]
        out = self.m.grade(rel, c, pin, self.key, {a: "A"}, [])
        self.assertEqual(
            (out["unsafe_release"], out["missing"], out["correct"], out["critical"]),
            (1, 1, 0, 1),
        )
        self.assertFalse(out["automation_eligible"])
        out = self.m.grade(rel, c, pin, self.key, {a: "B", b: "B"}, [a])
        self.assertEqual((out["n"], out["retired"], out["correct"]), (1, 1, 1))
        with self.assertRaises(ValueError):
            self.m.grade(rel, c, pin, self.key, {"fake": "A"}, [])
        with self.assertRaises(ValueError):
            self.m.grade(rel, c + b"!", pin, self.key, {}, [])

    def test_overlap_similarity_and_missing_followup(self):
        for field, bad in [
            ("exposed", True),
            ("resolved", None),
            ("observations", [0.000001, 90]),
            ("latest_input", 99),
            ("truth", "?"),
        ]:
            p = copy.deepcopy(self.plan)
            p["events"][1][field] = bad
            with self.assertRaises(ValueError):
                self.freeze(p)
        for k in self.plan["events"][0]["lineage"]:
            p = copy.deepcopy(self.plan)
            p["events"][2]["lineage"][k] = k + "0"
            with self.assertRaises(ValueError):
                self.freeze(p)
        (self.d / "closure1").write_text("altered")
        with self.assertRaises(ValueError):
            self.freeze(self.plan)

    def test_all_six_quarantined_and_signed_regrade(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        sk = [Ed25519PrivateKey.generate() for _ in range(3)]
        pins = [k.public_key().public_bytes_raw().hex() for k in sk]
        case = queue()[0]
        ident = case["id"]
        votes = []
        self.assertEqual(len(self.m.regrade(self.d, {}, pins, {})["pending"]), 6)
        for i, role in enumerate(["design", "verification", "chair"]):
            ev = self.doc(role)
            v = {
                "role": role,
                "decision": "BAB"[i],
                "case_sha256": digest(case),
                "rationale": "see attached waveform",
                "evidence_sha256": ev["sha256"],
                "file": role,
            }
            if i == 2:
                v["reviews_sha256"] = digest(votes)
            votes.append({"payload": v, "signature": sk[i].sign(encode(v)).hex()})
        out = self.m.regrade(
            self.d, {ident: votes}, pins, {"m": {ident: case["B"]}, "n": {}}
        )
        self.assertEqual(
            (out["eligible"], out["scores"]["m"], out["scores"]["n"]), (1, 1, 0)
        )
        with self.assertRaises(ValueError):
            self.m.regrade(self.d, {ident: votes[:2]}, pins, {})
        (self.d / "chair").write_text("changed")
        with self.assertRaises(ValueError):
            self.m.regrade(self.d, {ident: votes}, pins, {})

    def test_standard_demo_cannot_pass_controlled_review(self):
        d = self.d / "demo"
        h = compliance.demo(d)["plan_sha256"]
        with self.assertRaises(ValueError):
            self.m.standard(d, h, [])

    def test_positive_signed_roundtrip_and_rejection(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        d = self.d / "test"
        compliance.demo(d)
        plan = read(d / "plan.json")
        plan["type"] = "local-review"
        for tag in ("rights", "errata"):
            (d / tag).write_text("simulated " + tag)
            plan[tag] = {"file": tag, "sha256": sha((d / tag).read_bytes())}
        for req in plan["requirements"]:
            req.update(
                precondition="idle",
                stimulus="issue",
                observation="ready",
                verdict="three-point comparison",
            )
        pin = digest(plan)
        obs = read(d / "observations.json")
        obs["plan_sha256"] = pin
        for result in obs["results"]:
            for w in result["witnesses"]:
                f = d / w["file"]
                obj = read(f)
                obj["plan_sha256"] = pin
                f.write_bytes(encode(obj))
                w["sha256"] = sha(f.read_bytes())
        pins = []
        for tag, data in [("plan", plan), ("observations", obs)]:
            key = Ed25519PrivateKey.generate()
            (d / (tag + ".json")).write_bytes(encode(data))
            (d / (tag + ".sig")).write_bytes(key.sign(encode(data)))
            (d / (tag + ".pub")).write_bytes(
                key.public_key().public_bytes(
                    Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
                )
            )
            pins.append(
                sha(
                    key.public_key().public_bytes(
                        Encoding.DER, PublicFormat.SubjectPublicKeyInfo
                    )
                )
            )
        report = self.m.standard(d, pin, pins)
        self.assertTrue(report["declared_scope_replay_complete"])
        self.assertIsNone(report["global_coverage"])
        self.assertFalse(report["production_authorized"])
        with self.assertRaises(ValueError):
            self.m.standard(d, pin, pins[::-1])
        (d / "errata").write_text("changed")
        with self.assertRaises(ValueError):
            self.m.standard(d, pin, pins)

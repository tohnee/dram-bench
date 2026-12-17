import sys, unittest, os
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
import verify6
from v6 import ddr, debug, seal, paired
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature, InvalidTag


class Gates(unittest.TestCase):
    def setUp(self):
        self.key = os.urandom(32)
        self.plan = dict(
            scope="internal-review",
            cutoff=5,
            rights_sha256="c" * 64,
            protocol_sha256="d" * 64,
            events=[
                dict(
                    origin="ticket",
                    artifact_sha256=str(i) * 64,
                    groups=[str(i)],
                    split=k,
                    latest_input=i * 5,
                    as_of=5 * i + 1,
                    resolved=5 * i + 2,
                    critical=True,
                    observations=[i],
                    truth="A",
                )
                for i, k in enumerate(["dev", "test"])
            ],
        )

    def test_roundtrip(self):
        a, b, c = seal.freeze(self.plan, self.key)
        self.assertNotIn("truth", str(a))
        x = next(iter(a["items"]))
        for answer in ("B", "abstain", "A"):
            r = seal.score(a, b, c, self.key, {x: answer})
            self.assertEqual(
                (r["critical_wrong"], r["correct"], r["abstain"]),
                (answer == "B", answer == "A", answer == "abstain"),
            )

    def test_missing(self):
        a, b, c = seal.freeze(self.plan, self.key)
        with self.assertRaises(ValueError):
            seal.score(a, b, c, self.key, {})

    def test_modified(self):
        a, b, c = seal.freeze(self.plan, self.key)
        with self.assertRaises(ValueError):
            seal.score(a, b[:-1], c, self.key, {})
        with self.assertRaises(InvalidTag):
            seal.score(a, b, c, os.urandom(32), {})

    def reject(self, **kwargs):
        self.plan["events"][1].update(kwargs)
        with self.assertRaises(ValueError):
            seal.freeze(self.plan, self.key)

    def test_overlap(self):
        self.reject(groups=[" 0 "])

    def test_duplicate(self):
        self.reject(artifact_sha256="0" * 64)

    def test_features(self):
        self.reject(observations=[0])

    def test_nonfinite(self):
        self.reject(observations=[float("nan")])

    def test_future(self):
        self.reject(latest_input=10)

    def test_outcome(self):
        self.reject(resolved=6)

    def test_train_leaks(self):
        self.reject(split="dev")

    def test_label_source(self):
        self.reject(origin="model")

    def test_wrong_keys(self):
        with self.assertRaises(ValueError):
            seal.adjudicate({}, [], ["1" * 64] * 3)

    def votes(self, decisions):
        case = seal.queue()[0]
        keys = [Ed25519PrivateKey.generate() for _ in range(3)]
        pins = [k.public_key().public_bytes_raw().hex() for k in keys]
        votes = []
        for i, y in enumerate(decisions):
            p = dict(
                role=["design", "verification", "chair"][i],
                decision=y,
                case_sha256=ddr.digest(case),
                evidence_sha256="e" * 64,
                rationale="synthetic fixture only",
            )
            if i == 2:
                p.update(reviews_sha256=ddr.digest(votes))
            votes.append(dict(payload=p, signature=keys[i].sign(seal.encode(p)).hex()))
        return case, votes, pins

    def test_tie(self):
        with self.assertRaises(ValueError):
            seal.adjudicate(*self.votes(["A", "B"]))

    def test_chair(self):
        self.assertTrue(
            seal.adjudicate(*self.votes(["A", "B", "exclude"]))["arbitrated"]
        )

    def test_consensus(self):
        self.assertFalse(
            seal.adjudicate(*self.votes(["A", "A"]))["production_authority"]
        )

    def test_drift(self):
        case, v, p = self.votes(["A", "B", "A"])
        v[0]["payload"]["decision"] = "B"
        with self.assertRaises(InvalidSignature):
            seal.adjudicate(case, v, p)

    def test_extra_vote(self):
        with self.assertRaises(ValueError):
            seal.adjudicate(*self.votes(["B", "B", "A"]))

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            seal.unique([("a", 1), ("a", 2)])

    def test_exact(self):
        self.assertEqual(paired.exact([1] * 6 + [0] * 15), 0.03125)

    def test_tied(self):
        self.assertEqual(paired.exact([0] * 12), 1)

    def test_vectors(self):
        a = ddr.cases()
        self.assertEqual(len(set(x["id"] for x in a)), 52)
        self.assertEqual(sum(x["masked"] for x in a), 2)

    def test_variant(self):
        for r in debug.variants(1):
            self.assertGreater(r["prefix"][0][0], 0)
            self.assertEqual(
                r["ticks"][1] - r["prefix"][0 if r["rule"] == "tFAW" else -1][0],
                r["first_beat_gap"],
            )

    def test_bundle(self):
        self.assertIsNone(verify6.audit()["jedec_coverage"])

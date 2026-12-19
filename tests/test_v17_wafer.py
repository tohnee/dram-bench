"""Independent checks of the Q2 intake and the separate lot-tail experiment."""

import sys
import unittest
from functools import partial
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import encode, read, sha
from v17 import wafer as w
from v17 import wafer_review as q


def projection(token, labels):
    return {
        "token": token,
        "step_order": list(range(8)),
        "tuple_order": list(reversed(range(8))),
        "step_selected": labels,
        "tuple_selected": [7 - v for v in labels],
        "reference": labels,
    }


class ReviewedQ2(unittest.TestCase):
    def test_refusal_not_release(self):
        a, b, c = "a" * 64, "b" * 64, "c" * 64
        ref = {
            "x": projection(a, [1, 2]),
            "y": projection(b, [7]),
            "z": projection(c, []),
        }
        d = q.grade(list(ref), ref, {a: [5, 6], b: [], c: None})
        self.assertEqual(
            (d["released"], d["refused"], d["escape"], d["miss"]), (1, 1, 1, 0.5)
        )
        self.assertEqual(d["exact_all"], 1 / 3)
        all_refused = q.grade(list(ref), ref, {a: None, b: None, c: None})
        self.assertIsNone(all_refused["risk_released"])
        self.assertEqual(all_refused["exact_all"], 0)
        self.assertIsNone(d["official_score"])

    def test_reject_ambiguous_options(self):
        t = "1" * 64
        ref = {"x": projection(t, [1])}
        for p in ({}, {t: [True]}, {t: [8]}, {t: [0, 0]}, {t: [1], "unused": None}):
            with self.assertRaises(ValueError):
                q.grade(["x"], ref, p)
        for changed in (
            {"step_order": [1] * 8},
            {"tuple_selected": [2]},
            {"reference": [2]},
        ):
            with self.assertRaises(ValueError):
                q.grade(["x"], {"x": ref["x"] | changed}, {t: [6]})

    @unittest.skipUnless(find_spec("cryptography"), "requires cryptography")
    def test_signed_private_miniature(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        keys = [Ed25519PrivateKey.generate() for _ in range(2)]
        public = [
            k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
            for k in keys
        ]
        ids = {"train": ["a", "b"], "val": ["c"], "test": ["d"], "train_5pct": ["b"]}
        sizes = {"train": 2, "val": 1, "test": 1}
        verify = partial(q.vqa.verify, splits=sizes, nsmall=1)
        with (
            TemporaryDirectory() as td,
            patch.object(q.vqa, "verify", verify),
            patch.object(q, "read", return_value={}),
            patch.object(q, "paths", return_value=list("abcd")),
        ):

            def write(path, item):
                p = Path(td) / path
                p.parent.mkdir(exist_ok=True, parents=True)
                p.write_bytes(encode(item))
                return {"file": path, "sha256": sha(p.read_bytes())}

            pins = {}
            for name in q.ARTIFACTS:
                mode, split = name.split("/")
                if mode == "metadata":
                    data = {"dummy": split}
                else:
                    suffix = "_multiq" if mode == "tuple_generation" else ""
                    data = [
                        {
                            "id": i + suffix,
                            "image": i,
                            "conversations": [
                                {"from": "human", "value": "<image> Q2"},
                                {"from": "gpt", "value": "mock"},
                            ],
                        }
                        for i in ids[split]
                    ]
                pins[name] = write("annotations/" + name + ".json", data)["sha256"]
            t = "f" * 64
            proj = write("mapping.json", {"d": projection(t, [0, 1])})
            auth = write(
                "authorization.json",
                {
                    "approved": True,
                    "scope": "v17-reviewed-Q2",
                    "revision": q.REV,
                    "pins": pins,
                    "projection": proj,
                    "rights": write("dummy", {"mock": True}),
                },
            )["sha256"]
            signatures = {
                role: k.sign(q.message(role, auth)).hex()
                for role, k in zip(("QA", "FA"), keys)
            }
            write("reviews.json", signatures)
            preds = write(
                "predictions.json",
                {"authorization_sha256": auth, "choices": {t: [7, 6]}},
            )["sha256"]
            self.assertEqual(q.audit(td, auth, preds, *public)["exact_all"], 1)
            for bad in (public[::-1], [public[0]] * 2):
                with self.assertRaises(ValueError):
                    q.audit(td, auth, preds, *bad)
            write("mapping.json", {"d": projection(t, [])})
            with self.assertRaises(ValueError):
                q.audit(td, auth, preds, *public)


class LotTail(unittest.TestCase):
    def test_snapshot(self):
        self.assertEqual(w.verify()["WM811K_tail_events"], 38)
        d = read(w.RESULT)
        d["WM811K"]["methods"]["trend"]["test_blocks"][0]["escape"] += 1
        with self.assertRaises(ValueError):
            w.audit_summary(d)

    def test_denominators_and_ties(self):
        records = [(1, 0.2, "A"), (0, 0.3, "B"), (1, 0.4, "C")]
        self.assertEqual(w.decision(records, 0.2)["risk_released"], 1)
        self.assertEqual(w.decision(records, 0.2)["miss"], 0.5)
        self.assertIsNone(w.decision(records, 0.1)["risk_released"])
        self.assertIsNone(w.decision(records[1:2], 0.5)["miss"])
        self.assertEqual(w.quantile(list(range(100)), 99), 98)
        self.assertEqual(w.fraction([(1, 2), (1, 8)]), 0.2)

    def test_held_tail_mutation_cannot_change_scores_or_thresholds(self):
        salt = read(w.PLAN)["salt"]
        data = {
            i: ((i % 10 / 100, i % 3 / 80, i % 4 / 90), i / 10000)
            for i in range(1, 1100)
        }
        a = w.run(data)
        b = w.run(
            {
                k: (x, 0.95 if w.partition(k, salt) >= 5 else y)
                for k, (x, y) in data.items()
            }
        )
        for key in ("scores_digest", "split_digest", "tail_delta"):
            self.assertEqual(a[key], b[key])
        for key in a["methods"]:
            self.assertEqual(
                a["methods"][key]["threshold"], b["methods"][key]["threshold"]
            )
        self.assertNotEqual(a["test_positive"], b["test_positive"])

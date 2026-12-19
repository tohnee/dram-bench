"""Exercise both local views, including a complete miniature signed paired submission."""

import sys
import unittest
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import encode, sha
from v17 import wafer_review as q
from v18 import wafer as w


def projection(token, labels):
    return {
        "token": token,
        "step_order": list(range(8)),
        "tuple_order": list(reversed(range(8))),
        "step_selected": labels,
        "tuple_selected": [7 - v for v in labels],
        "reference": labels,
    }


class PairedMaps(unittest.TestCase):
    def test_official_score_empty(self):
        result = w.verify()
        self.assertIsNone(result["official_score"])
        s = result["local"]["semantic"]
        self.assertEqual(s["binary_pair_correct"], s["n"])
        self.assertLess(s["exact_all"], 0.1)

    def test_option_permutation(self):
        for bits in range(256):
            view = w.order("some token", bits)
            self.assertEqual(w.mask(q.decode(view, w.selected(bits, view))), bits)
        for bits in (True, -1, 256):
            with self.assertRaises(ValueError):
                w.selected(bits, list(range(8)))

    def test_missing_component_and_abstention(self):
        result = w.paired([(3, 3, 1), (1, None, 1), (0, 0, 0), (1, 0, 0)])
        self.assertEqual(result["omits_component"], 2)
        self.assertEqual(result["exact_all"], 0.25)
        self.assertEqual(result["risk_released"], 0.5)
        self.assertEqual(result["miss_rate"], 1 / 3)
        self.assertIsNone(w.paired([(3, 3, None)])["risk_released"])

    def test_single_view_failure(self):
        self.assertEqual(w.paired([(9, 9, 8)])["paired_exact"], 0)
        for case in [(2, 1, False), (True, 0, 0), (8, 256, None)]:
            with self.assertRaises(ValueError):
                w.paired([case])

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

            def step(label):
                return write(
                    "step.json",
                    {
                        "view": "step",
                        "authorization_sha256": auth,
                        "choices": {t: label},
                    },
                )["sha256"]

            right = step([0, 1])
            self.assertEqual(
                w.authorized(td, auth, preds, right, *public)["reviewed_projection"][
                    "paired_exact"
                ],
                1,
            )
            wrong = step([7, 6])
            self.assertEqual(
                w.authorized(td, auth, preds, wrong, *public)["reviewed_projection"][
                    "paired_exact"
                ],
                0,
            )
            with self.assertRaises(ValueError):
                w.authorized(td, auth, preds, right, *public)
            with self.assertRaises(ValueError):
                w.authorized(td, auth, preds, step([0, 0]), *public)
            with self.assertRaises(ValueError):
                w.authorized(td, auth, preds, step(None), *public[::-1])

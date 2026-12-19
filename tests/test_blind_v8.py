import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


def example(i):
    return {
        "track": "controller",
        "family": "family" + str(i),
        "brief": "Count returned buffers net of occupied entries. Return x offset by "
        + str(i)
        + " as an integer. All inputs are integers.",
        "examples": [[n, n + i] for n in range(2)],
        "checks": [[n, n + i] for n in range(2, 36)],
        "reference": "function solve(x){return x+" + str(i) + ";}",
    }


class Blind(unittest.TestCase):
    def setUp(self):
        from v8 import blind

        self.b = blind

    def test_varying_parameters_do_not_duplicate_families(self):
        item = example(3)
        self.b.validate([item])
        for key, value in [("family", item["family"]), ("brief", item["brief"])]:
            with self.assertRaises(ValueError):
                self.b.validate([item, {**example(4), key: value}])
        for new in (
            item["checks"][:-1] + [item["examples"][0]],
            item["checks"] * 2,
            [],
        ):
            with self.assertRaises(ValueError):
                self.b.validate([{**item, "checks": new}])

    def test_engine_executes_code_and_rejects_unsafe_outputs(self):
        x = example(2)
        self.assertEqual(self.b.grade(x, x["reference"])["passed"], True)
        for src in (
            "function solve(x){return true}",
            "function solve(x){return x+1}",
            "function solve(x){return require('fs')}",
            "function solve(x){while(true){}}",
            "return 4",
            "function solve(x){return Infinity}",
        ):
            self.assertFalse(self.b.grade(x, src)["passed"])
        self.assertTrue(
            self.b.grade(x, "\x60\x60\x60js\n" + x["reference"] + "\n\x60\x60\x60")[
                "passed"
            ]
        )

    def test_prompt_has_no_key_and_wrong_pin_fails(self):
        x = example(7)
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            pin = self.b.seal([x], root / "batch", root / "key")
            tasks = self.b.opened(root / "batch", root / "key", pin)
            self.assertEqual(list(tasks.values()), [x])
            self.assertNotIn("return x+", self.b.prompt(x))
            self.assertNotIn(x["brief"].encode(), (root / "batch").read_bytes())
            with self.assertRaises(ValueError):
                self.b.opened(root / "batch", root / "key", "1" * 64)
            with self.assertRaises((FileExistsError, ValueError)):
                self.b.seal([x], root / "batch", root / "key")
            self.assertEqual(os.stat(root / "key").st_mode & 0o077, 0)
            self.assertFalse(self.b.grade(x, "function solve(x){return x+8}")["passed"])

    def test_public_example_overfit_and_reference_drift(self):
        x = example(5)
        self.assertFalse(
            self.b.grade(x, "function solve(x){return [5,6][x]}")["passed"]
        )
        x["checks"][0][1] = 987
        with self.assertRaises(ValueError):
            self.b.validate([x])

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))


class Stress(unittest.TestCase):
    def test_new_mechanism_per_domain_early_registration(self):
        from v8 import blind, stress, study

        items = {
            k: {
                "track": k,
                "family": "family" + k,
                "brief": "test only documented dummy",
                "examples": [[1, 2], [2, 3]],
                "checks": [None] * 48,
            }
            for k in blind.TRACKS
        }
        with tempfile.TemporaryDirectory() as d, patch.object(
            study.subprocess, "check_output", return_value="test"
        ):
            root = Path(d)
            pin = stress.register(root / "a", items, "a" * 64, "b" * 64, "c" * 64)
            plan = study.locked(root / "a", pin)
            self.assertEqual(plan["pilot_closure"], "c" * 64)
            self.assertEqual(len(plan["order"]), 6)
            with self.assertRaises(ValueError):
                stress.register(
                    root / "b",
                    dict(items, extra=items["fab"]),
                    "a" * 64,
                    "b" * 64,
                    "c" * 64,
                )
            with self.assertRaises(ValueError):
                study.locked(root / "a", "1" * 64)

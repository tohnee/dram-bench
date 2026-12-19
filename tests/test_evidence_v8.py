import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


class Evidence(unittest.TestCase):
    def test_public_result_cannot_upgrade_missing_or_alter_timing(self):
        from v8 import evidence as e

        p = e.read(e.R / "pilot-plan.json")
        r = e.read(e.R / "pilot.json")
        v = e.read(e.R / "pilot-validation.json")
        e.validate(p, r, v, 3)
        for field in ["seconds", "receipt", "delivered"]:
            corrupt = deepcopy(r)
            row = next(iter(corrupt["records"].values()))
            row[field] = {
                "seconds": -1,
                "receipt": "a" * 64,
                "delivered": not row["delivered"],
            }[field]
            with self.assertRaises(ValueError):
                e.validate(p, corrupt, v, 3)
        corrupt = deepcopy(r)
        corrupt["by_provider"]["Google"]["passed"] = 0
        with self.assertRaises(ValueError):
            e.validate(p, corrupt, v, 3)

    def test_package_authentication_and_manifest(self):
        from v8 import evidence as e

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            files = {"private/prompt": b"secret document", "private/solution": b"test"}
            pin = e.lock_files(files, root / "envelope", root / "secret")
            self.assertNotIn(b"secret document", (root / "envelope").read_bytes())
            self.assertEqual(e.unpack(root / "envelope", root / "secret", pin), files)
            with self.assertRaises(ValueError):
                e.unpack(root / "envelope", root / "secret", "1" * 64)
            with self.assertRaises(ValueError):
                e.lock_files({"../problem": b"oops"}, root / "a", root / "b")

    def test_resample_rejects_stale_masks(self):
        from v8 import evidence as e

        records = e.read(e.R / "resample.json")
        ids = set(records["replay"])
        self.assertEqual(e.check_resample(records, ids)["n"], 6144)
        with self.assertRaises(ValueError):
            e.check_resample(records, ids - {next(iter(ids))})
        case = next(iter(records["replay"].values()))
        case["matched"] = 257
        with self.assertRaises(ValueError):
            e.check_resample(records, ids)

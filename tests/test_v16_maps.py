"""Frozen X60 scores must be reproducible without the original wafer images."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import encode, read, sha
from v15 import audit


class TestX60(unittest.TestCase):
    def setUp(self):
        self.cells = next(iter(read("results/v15/sensitivity.json").values()))
        self.cell = self.cells["250"]
        self.good = {
            "status": "ok",
            "predictions": self.cell["predictions"],
            "metrics": self.cell["metrics"],
            "prediction_hash": sha(encode(self.cell["predictions"])),
        }

    def test_valid_scores_bound_to_labels(self):
        audit.validate_submission("maps", self.good)
        v = [[0]] * 288
        wrong = {**self.good, "predictions": v, "prediction_hash": sha(encode(v))}
        with self.assertRaises(ValueError):
            audit.validate_submission("maps", wrong)
        with self.assertRaises(ValueError):
            audit.validate_submission("maps", self.good, [])
        with self.assertRaises(ValueError):
            audit.validate_submission("maps", {**self.good, "predictions": v})

    def test_invalid_and_timeout_do_not_score(self):
        audit.validate_submission("maps", {"status": "invalid_prediction"})
        for reason in ("invalid_prediction", "interrupted", "timeout", "missing"):
            with self.assertRaises(ValueError):
                audit.validate_submission("maps", {**self.good, "status": reason})
        for reason in ("interrupted", "timeout", "missing"):
            with self.assertRaises(ValueError):
                audit.validate_submission("maps", {"status": reason})

    def test_diagnostic_requires_all_cases(self):
        audit.validate_map_cell(self.cell)
        audit.validate_map_cell(self.cells["50"])
        interrupted = {"valid": 287, "interrupted": 1}
        audit.validate_map_cell({"outcomes": interrupted})
        for wrong in [
            {**self.cell, "predictions": [[0]] * 288},
            {**self.cell, "outcomes": interrupted},
            {"outcomes": {"valid": 288}},
            {"outcomes": {"valid": 287, "interrupted": True}},
            {"outcomes": {"valid": 289, "invalid": -1}},
            {"outcomes": {"unknown": 288}},
        ]:
            with self.assertRaises(ValueError):
                audit.validate_map_cell(wrong)

    def test_stale_projection_rejected(self):
        cache = deepcopy(read("data/v15/maps-labels.json"))
        cache["bits"]["center"] = "0" * 96
        with (
            patch.object(audit, "read", return_value=cache),
            self.assertRaises(ValueError),
        ):
            audit.validate_submission("maps", self.good)

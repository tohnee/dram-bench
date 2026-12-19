"""Synthetic controls, scoring failures, incident lineage and frozen transfer tests."""

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
from v11.core import digest, encode, read
from v12 import events as ev
from v12 import evidence, field, panel, transfer
from v12 import statistics12 as stats


class FieldTests(unittest.TestCase):
    def setUp(self):
        self.units = [
            dict(
                family="DDR5" if i == 0 else "HBM4",
                unit="die",
                mode="field",
                split="dev" if not i else "test",
                start_hour=10 if i else 0,
                stop_hour=20 if i else 10,
                **{k: k + str(i) for k in field.KEYS},
            )
            for i in range(3)
        ]
        self.events = [
            {
                "incident": "i1",
                "alert": a,
                "die": "die1",
                "hour": 12,
                "closed_hour": 18,
                "severity": "UE",
                "closure_digest": "d" * 64,
                "injected": False,
                "exposed": False,
            }
            for a in ["a1", "a2"]
        ]

    def test_nonfailing_die_in_denominator(self):
        result = field.aggregate(self.units, self.events, 10)
        self.assertEqual(result["duplicates_collapsed"], 1)
        self.assertEqual(
            result["audit"]["test/HBM4"],
            {
                "dies": 2,
                "die_hours": 20,
                "incidents": 1,
                "affected": 1,
                "ue": 1,
                "incident_rate_per_billion_die_hours": 5e7,
            },
        )
        self.assertFalse(result["rankable"])
        self.assertEqual(result["audit"]["dev/DDR5"]["incidents"], 0)

    def test_reject_overlap_and_aggregate(self):
        for edit in [
            {"unit": "GPU"},
            {"mode": "sim"},
            {"start_hour": 9},
            {"lot": " Ｌｏｔ0"},
            {"part": "unknown"},
            {"die": "die2"},
            {"start_hour": True},
        ]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                field.aggregate(
                    [self.units[0], self.units[1] | edit, self.units[2]],
                    self.events,
                    10,
                )

    def test_reject_misattribution(self):
        for edit in [
            {"hour": 20},
            {"closed_hour": 12},
            {"injected": True},
            {"exposed": True},
            {"alert": " A1 "},
            {"die": "die2"},
            {"incident": "new"},
            {"severity": "CE"},
            {"die": "na"},
        ]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                field.aggregate(self.units, [self.events[0], self.events[1] | edit], 10)
        with self.assertRaises(ValueError):
            field.aggregate(
                self.units,
                [self.events[0] | {"die": "die0", "hour": 7, "closed_hour": 10}],
                10,
            )

    def test_receipts_are_pinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def ref(name):
                (root / name).write_text("synthetic fixture " + name)
                return {"file": name, "sha256": digest(root / name)}

            close = ref("closure")
            item = {
                "scope": "field-audit",
                "roster_complete": True,
                "rights": ref("rights"),
                "roster_evidence": ref("roster"),
                "adjudication": ref("review"),
                "cutoff_hour": 10,
                "roster": self.units,
                "events": [
                    e | {"closure": close, "closure_digest": close["sha256"]}
                    for e in self.events
                ],
            }
            p = root / "field.json"
            p.write_bytes(encode(item))
            pin = digest(p)
            self.assertEqual(field.audit(tmp, pin)["enterprise"], "pending")
            with self.assertRaises(ValueError):
                field.audit(tmp, "a" * 64)
            (root / "closure").write_text("changed")
            with self.assertRaises(ValueError):
                field.audit(tmp, pin)


class Controls(unittest.TestCase):
    def test_second_layout_and_pool(self):
        x = {
            "f": [[0, 0], [1, 0], [2, 1]],
            "s": [[1, 0, [0]], [1, 0, [1, 2]], [1, 0, [0, 1]]],
            "cap": [1],
            "ban": [],
        }
        self.assertEqual(ev.repair(x), [1, 1, 2])
        self.assertEqual(ev.repair(x | {"cap": [0]}), [])
        x["f"] = [[0, 0], [0, 0], [0, 0]]
        x["s"] = [[1, 0, [0]], [1, 0, [1]]]
        self.assertEqual(ev.repair(x | {"cap": [2], "ban": [[0, 1]]}), [])
        self.assertEqual(ev.repair(x | {"cap": [2]}), [2, 1, 3])

    def test_five_endpoints(self):
        x = {
            "jobs": [[0, 7, 0, 0, 1]] * 5,
            "diff": 1,
            "same": 1,
            "other": 1,
            "window": 7,
        }
        self.assertEqual(ev.refresh(x), [7, 120])
        self.assertEqual(ev.refresh(x | {"window": 8}), [])
        self.assertEqual(
            ev.refresh(x | {"jobs": [[0, 1, 0, 0, 2], [2, 4, 1, 1, 3]]}), [4, 1]
        )

    def test_bad_answers_and_nonrepeatability(self):
        for z in ([True], [1, 1], [5, 4], [11], {}, None):
            self.assertIsNone(ev.metric("swap", [], z))
        self.assertEqual(ev.metric("bank", [0, 1, 2, 4, 0, 0, 0, 0], [2, 3]), 1)
        self.assertIsNone(ev.metric("bank", [1] * 8, [3, 3]))
        with patch.object(
            panel.blind,
            "guest",
            side_effect=[
                {"outputs": [[1]]},
                {"outputs": [[2]]},
                {"error": "timeout"},
                {},
            ],
        ):
            self.assertEqual(
                panel.judge("swap", [{"x": {}, "y": [1]}] * 2, "unused"),
                {"points": [0, 0], "invalid": 1, "unstable": 1},
            )

    def test_missing_does_not_become_zero(self):
        result = stats.compare(
            ["a", "b"], {"M": {"a": [1], "b": None}, "N": {"a": [0], "b": [1]}}
        )[0]
        self.assertEqual((result["matched"], result["p"]), (1, 1))
        self.assertEqual(stats.flip([1] * 4), 0.125)
        self.assertEqual(transfer.binom_tail(6, 0), 0.03125)

    def test_reject_changed_panel(self):
        plan = read(panel.PLAN)
        raw = read(ev.R / "panel.json")
        for edit in [
            {"receipt": raw["models"][ev.MODELS[1]]["bank"]["receipt"]},
            {"points": [True] * 29},
            {"tokens": 64001},
        ]:
            forged = copy.deepcopy(raw)
            forged["models"][ev.MODELS[0]]["bank"].update(edit)
            with self.assertRaises(ValueError):
                stats.analyze(forged, plan)

    def test_transfer_design(self):
        f = transfer.freeze()
        self.assertEqual(f, read(transfer.LOCK))
        for full, missing, alias, renamed in transfer.cohort(f["seed"]):
            self.assertEqual(full["x"]["rows"][:10], missing["x"]["rows"])
            self.assertEqual(full["y"], alias["y"])
            self.assertEqual(len({(r[0], r[1]) for r in alias["x"]["rows"]}), 4)
            self.assertEqual(
                [r[-2:] for r in missing["x"]["rows"]],
                [r[-2:] for r in reversed(renamed["x"]["rows"])],
            )
        data = read(ev.R / "transfer-predictions.json")
        self.assertEqual(transfer.analyze(data), read(ev.R / "transfer.json"))
        data[ev.MODELS[0]][1] = [99]
        with self.assertRaises(ValueError):
            transfer.analyze(data)

    def test_inventory(self):
        x = evidence.inventory()
        self.assertEqual(x["partial"], ["B035", "B051", "B097"])
        self.assertEqual((len(x["pending_p1"]), x["pending_all"]), (8, 75))

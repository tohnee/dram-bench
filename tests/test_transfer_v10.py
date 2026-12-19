"""Network-free checks. Only synthetic fixtures and the released aggregates."""

import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))
from v6.seal import digest, score
from v10 import (
    cases,
    custody,
    dft,
    diagnostics,
    drc,
    evidence,
    fab,
    isolate,
    novelty,
    phm,
    rtl,
    submit,
    transfer,
    wafer,
)
from v10.core import D, R, encode, read, sha


class Enrollment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "input"
        self.source.mkdir()

        def doc(name):
            (self.source / name).write_text(name)
            return dict(file=name, sha256=sha(name.encode()))

        self.plan = dict(
            scope="internal-review",
            trained_through=2,
            cutoff=10,
            rights=doc("rights"),
            protocol=doc("protocol"),
            events=[],
        )
        for i in (0, 1):
            s = str(i)
            self.plan["events"].append(
                dict(
                    origin="ticket",
                    step=["CP", "FT"][i],
                    ticket=doc("ticket" + s),
                    closure=doc("closure" + s),
                    latest_input=5 + i * 10,
                    as_of=6 + i * 10,
                    resolved=7 + i * 10,
                    split=["dev", "test"][i],
                    critical=bool(i),
                    truth="AB"[i],
                    observations=[3 * i, 99],
                    exposed=False,
                    lineage={
                        k: k + s for k in ("design", "cause", "lot", "wafer", "tool")
                    },
                    available_at=[3 + 10 * i, 5 + 10 * i],
                    parent_incident="incident" + s,
                    product_family="fam" + s,
                    mask_revision="rev" + s,
                    test_program_family="prog" + s,
                )
            )

    def reject(self, **kw):
        plan = copy.deepcopy(self.plan)
        plan["events"][1].update(kw)
        with self.assertRaises(ValueError):
            custody.audit(plan, digest(plan))

    def test_incident_and_product_aliases(self):
        custody.audit(self.plan, digest(self.plan))
        self.reject(parent_incident="ＩＮＣＩＤＥＮＴ０")
        self.reject(product_family=" FAM0 ")
        self.reject(mask_revision="rev0")
        self.reject(test_program_family="prog0")
        self.reject(product_family="未知")

    def test_time_and_exposure(self):
        self.reject(available_at=[2, 16])
        self.reject(available_at=[15])
        self.reject(available_at=[15, True])
        self.reject(exposed=True)
        self.reject(origin="notice")
        self.reject(resolved=16)
        self.reject(step="simulator")
        self.reject(lineage=dict(self.plan["events"][1]["lineage"], lot="lot0"))

    def test_end_to_end_private_example(self):
        try:
            import cryptography  # noqa: F401
        except ImportError:
            self.skipTest("optional custody encryption")
        key = self.root / "key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        (self.source / "plan.json").write_bytes(encode(self.plan))
        dest = self.root / "dest"
        pin = custody.freeze(
            [str(self.source), digest(self.plan), str(key), str(dest)]
        )["commitment"]
        rel = read(dest / "prompts.json")
        self.assertEqual(list(rel["items"].values()), [[3, 99]])
        self.assertNotIn("incident", str(rel))
        r = score(
            rel,
            (dest / "truth.enc").read_bytes(),
            pin,
            key.read_bytes(),
            {next(iter(rel["items"])): "B"},
        )
        self.assertEqual(r["correct"], 1)


class Accuracy(unittest.TestCase):
    def test_weighting(self):
        y = [["A1", [[0, 10], [1, 1]]], ["B1", [[0, 1]]], ["C1", [[0, 1]]]]
        r = transfer.score(y, [[0, 0], [0], [0]])
        self.assertAlmostEqual(r["module_macro_mae"], 1 / 6)
        self.assertAlmostEqual(r["event_brier"], 1 / 13)
        for x in (True, -1, 1.01, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                transfer.score(y, [[x, 0], [0], [0]])

    def test_tied_alarm_rank_and_no_events(self):
        y = [
            [["08_M01", i, ["leak"] if i == 0 else []] for i in range(10)]
            + [["09_M02", 20, []]]
        ]
        r = phm.score(y, [[0] * 11])
        self.assertEqual(r["all_modes"]["ap"], 1 / 11)
        self.assertEqual(r["all_modes"]["recall_at_budget"], 2 / 11)
        self.assertIsNone(r["by_tool"]["09_M02"]["ap"])
        with self.assertRaises(ValueError):
            phm.score(y, [[0] * 10])

    def test_masks_and_muting(self):
        m = [[5] * 6 for i in range(20)]
        m[2][0] = 2
        item = dict(product=3, x=[5] * 20, y=[0], mask=list(range(6)), mute=m)
        isolate.inspect([item])
        for other in [[item, item], [dict(item, y=[])], [dict(item, mask=[0] * 6)]]:
            with self.assertRaises(ValueError):
                isolate.inspect(other)

    def test_exact_and_partial(self):
        y = [[k] for k in range(6)] + [[], [0, 1]]
        r = isolate.assess(y, y[:-1] + [[]])
        self.assertEqual((r["hits"], r["false_clear"]), (7, 1))
        for p in [[0, 0], [0, False], [1, 0], [6], ["0"], [0, 1, 2]]:
            with self.assertRaises(ValueError):
                isolate.assess(y, y[:-1] + [p])

    def test_novelty(self):
        self.assertEqual(novelty.distance([1, None], [3, 500]), 2)
        r = novelty.binary([0, 0, 1, 1], [1, 1.1, 2, 3])
        self.assertEqual(r["balanced_accuracy"], 0.75)
        self.assertEqual(r["known_alerts"], 1)

    def test_public_work_order_counts(self):
        self.assertEqual(
            cases.replay()["counts"],
            dict(quality_return=5, memory_notice=2, fab_disclosure=1),
        )
        cuts, grade = submit.bundle("cases")
        self.assertEqual(len(cuts[0]), 8)
        self.assertTrue(all(len(v) == 1 for v in cuts[0]))
        self.assertNotIn("QEM-", str(cuts))
        self.assertEqual(
            grade([[["pending", "pending"], ["unconfirmed", "returned_units"]]] * 8)[
                "complete"
            ],
            3,
        )
        with self.assertRaises(ValueError):
            grade([])

    def test_no_wafer_label_padding(self):
        y = [["Normal"], ["A", "B"], ["A"]]
        self.assertEqual(
            wafer.grade(y, [["Normal"], ["A"], ["A"]])["groups"]["compound"]["rate"], 0
        )
        for wrong in [["Normal", "B"], ["A", "A"], ["Unknown"], []]:
            with self.assertRaises(ValueError):
                wafer.grade(y, [wrong, *y[1:]])

    def test_all_evidence_required(self):
        d = dict.fromkeys("abcdefg")
        rows = [("q", "one", "?", {"a", "g"})]
        r = fab.grade(d, rows, [list("abcdef")])["overall"]
        self.assertEqual((r["complete"], r["recall_at_6"]), (0, 0.5))
        with self.assertRaises(ValueError):
            fab.grade(d, rows, [list("aaaaag")])

    def test_geometry_scope(self):
        r = {
            "categories_json": "[1]",
            "layers_json": "[1]",
            "gold_drc": 'x = input(1, 0)\nx.width(0.5.um).output("id")',
        }
        self.assertEqual(drc.parse(r)[:3], (1, 0, "width"))
        self.assertIsNone(
            drc.parse(dict(r, gold_drc=r["gold_drc"] + "\ny = input(2, 0)"))
        )

    def test_clock_select(self):
        mod = dict(
            netnames={
                k: dict(bits=[i]) for i, k in enumerate(["a", "b", "test_i", "y"])
            },
            ports={"test_i": dict(direction="input")},
            cells={
                "mux": dict(type="$mux", connections=dict(A=[0], B=[1], S=[2], Y=[3]))
            },
        )
        self.assertTrue(dft.check({"d": mod}, ("y", "b", "a")))
        self.assertFalse(dft.check({"d": mod}, ("y", "a", "b")))

    def test_known_difference(self):
        self.assertEqual(rtl.diff([b"h", b"0,0"], [b"h", b"0,x"]), "other")
        self.assertEqual(rtl.diff([b"h", b"0,0"], [b"h", b"0,1"]), "known")

    def test_cluster_floor(self):
        a = {"A": 1, "B": 1, "C": 1}
        self.assertEqual(diagnostics.paired(a, a)["minimum_two_sided_sign_p"], 0.25)

    def test_primary_never_substituted(self):
        p = read(D / "protocol.json")
        r = read(R / "pilot.json")
        for mutation in ("try_again", "count_missing"):
            new = copy.deepcopy(r)
            if mutation == "try_again":
                new["providers"]["OpenAI"]["isolate"]["status"] = "ok"
            else:
                new["providers"]["Google"] = {}
            with self.assertRaises(ValueError):
                evidence.inspect_trial(p, new)

    def test_public_integrity(self):
        a = evidence.verify()
        self.assertEqual(
            (len(a["added"]), len(a["remaining_p1"]), a["remaining"]), (7, 18, 85)
        )
        self.assertFalse(a["rankable"])
        self.assertEqual(a["internal_tickets"], 0)
        self.assertEqual(
            read(D / "packets.json")["reserve"]["use"], "unissued at sealing"
        )

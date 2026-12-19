"""Offline trial, all generated and unsigned except synthetic model fixtures."""

import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path("tools").resolve()))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_v18_arms import Trial, token
from v11.core import encode, sha
from v18 import arms_form as form


class Forms(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.t = Trial(self.root)
        self.args = self.t.enroll()
        self.ref = self.t.c.store("decision/features", self.t.c.features)

    def model(self):
        self.t.decide()
        self.t.lock_actions()
        batch = json.loads((self.t.c.root / "arms-bundle.json").read_bytes())
        return batch["receipts"]["model"]

    def senior(self):
        return form.prepare("senior", *self.args, self.ref)

    def assisted(self):
        return form.prepare("assisted", *self.args, self.ref, self.model())

    def test_senior_only_sees_projected_packet(self):
        packet = self.senior()
        self.assertIsNone(packet["advice_sha256"])
        self.assertNotIn("advice", packet)
        self.assertNotIn("model_key", packet)
        self.assertNotIn(self.t.credentials["senior"]["principal"], str(packet))
        self.assertNotIn('"d0"', json.dumps(packet))
        self.assertFalse((self.t.c.root / "arms-decided").exists())
        self.assertFalse((self.t.c.root / "adjudication.json").exists())
        blank = form.template(packet)
        self.assertTrue(all(r["release"] is None for r in blank["actions"]))
        with self.assertRaises(ValueError):
            form.draft(packet, blank)

    def test_same_input_and_no_roles_swapped(self):
        independent = self.senior()
        assisted = self.assisted()
        self.assertEqual(independent["input"], assisted["input"])
        self.assertNotEqual(
            independent["reviewer_key_sha256"], assisted["reviewer_key_sha256"]
        )
        for role, bad in (("senior", assisted), ("assisted", independent)):
            with self.assertRaises(ValueError):
                form.verify(role, bad)
        with self.assertRaises(ValueError):
            form.review(independent, form.template(assisted))

    def test_prepare_requires_exact_signed_advice(self):
        with self.assertRaises(ValueError):
            form.prepare("assisted", *self.args, self.ref)
        ref = self.model()
        with self.assertRaises(ValueError):
            form.prepare("senior", *self.args, self.ref, ref)
        receipt = json.loads((self.t.c.root / ref["file"]).read_bytes())
        receipt["payload"]["model_tokens"] = 1
        tampered = self.t.c.store(ref["file"], receipt)
        with self.assertRaises(ValueError):
            form.prepare("assisted", *self.args, self.ref, tampered)

    def test_verifies_signature_again_offline(self):
        assist = self.assisted()
        receipt = assist["advice"]
        receipt["signature"] = "0" * 128
        assist["advice_sha256"] = sha(encode(receipt))
        with self.assertRaises(ValueError):
            form.verify("assisted", assist)

    def test_budget_and_draft(self):
        assist = self.assisted()
        self.assertFalse((self.t.c.root / "adjudication.json").exists())
        edits = form.template(assist)
        usage = form.review(assist, edits)
        self.assertFalse(usage["ready"])
        self.assertEqual(usage["products"]["DDR5"]["unanswered"], 4)
        self.assertEqual(usage["products"]["DDR5"]["remaining_seconds"], 60)
        for r in edits["actions"]:
            r["release"] = False
        self.assertEqual(
            form.review(assist, edits)["products"]["DDR5"]["remaining_seconds"], -120
        )
        with self.assertRaises(ValueError):
            form.draft(assist, edits)
        edits["actions"] = self.t.payloads["assisted"]["actions"]
        draft = form.draft(assist, edits)
        self.assertTrue(draft["unsigned"])
        self.assertNotIn("signature", draft)
        self.assertNotIn("human_seconds", draft)
        self.assertEqual(
            draft["advice_sha256"], self.t.payloads["assisted"]["advice_sha256"]
        )
        self.assertEqual(draft["actions"], self.t.payloads["assisted"]["actions"])
        self.assertNotEqual(draft["actions"], self.t.payloads["model"]["actions"])

    def test_no_deleted_or_default_release(self):
        packet = self.senior()
        for mode in ("missing", "extra", "repeat", "zero"):
            edits = form.template(packet)
            rows = edits["actions"]
            if mode == "missing":
                rows.pop()
            elif mode == "extra":
                rows.append({"alias": token("other"), "release": True})
            elif mode == "repeat":
                rows[2] = rows[0]
            else:
                rows[0]["release"] = 0
            with self.assertRaises(ValueError):
                form.review(packet, edits)

    def test_pin_and_write_once(self):
        p = self.root / "form"
        pin = form.save(p, self.senior())
        self.assertEqual(p.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            form.save(p, {"overwrite": True})
        with self.assertRaises(ValueError):
            form.read(p, token("other"))
        payload = deepcopy(form.read(p, pin))
        payload["input"]["cases"][0]["die"] = "D0"
        payload["input_sha256"] = sha(encode(payload["input"]))
        with self.assertRaises(ValueError):
            form.verify("senior", payload)

    def test_commands(self):
        def run(*args):
            console = StringIO()
            with (
                patch.object(sys, "argv", ["forms", *map(str, args)]),
                redirect_stdout(console),
            ):
                form.main()
            return json.loads(console.getvalue())

        key = self.model()
        for role in ("senior", "assisted"):
            path = self.root / role
            extra = (
                ["--model", key["file"], key["sha256"]] if role == "assisted" else []
            )
            pin = run(
                "prepare",
                role,
                *self.args,
                self.ref["file"],
                self.ref["sha256"],
                path,
                *extra,
            )["form_sha256"]
            template = self.root / (role + "-template")
            view = run("view", role, path, pin, template)
            self.assertEqual("model_actions" in view, role == "assisted")
            self.assertFalse(run("check", role, path, pin, template)["ready"])
            edits = form.read(template)
            edits["actions"] = self.t.payloads[role]["actions"]
            template.write_bytes(encode(edits))
            self.assertTrue(run("check", role, path, pin, template)["ready"])
            file = self.root / (role + "-unsigned")
            run("draft", role, path, pin, template, file)
            self.assertEqual(
                form.read(file)["actions"], self.t.payloads[role]["actions"]
            )

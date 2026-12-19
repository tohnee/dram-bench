import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("tools").resolve()))


class Paired(unittest.TestCase):
    def setUp(self):
        from v8 import pair

        self.p = pair
        self.spec = {
            k: {
                "model": "dummy-model-" + k,
                "snapshot": "revision-one",
                "harness_sha256": "e" * 64,
                "subscription_only": True,
                "balance_fallback": False,
                "tools": False,
            }
            for k in ["Anthropic", "OpenAI"]
        }
        self.spec.update({k: None for k in pair.WIRES if k not in self.spec})
        self.items = {
            "t": {
                "track": "eda",
                "family": "dummy",
                "brief": "Output the input as is.",
                "examples": [[0, 0], [1, 1]],
                "checks": [[i, i] for i in range(2, 50)],
            }
        }

    def test_different_seals_and_missing_freeze(self):
        p = self.p
        a = p.register(self.items, "a" * 64, self.spec)
        b = p.register(self.items, "b" * 64, self.spec)
        self.assertNotEqual(a["sha256"], b["sha256"])
        self.assertEqual(len(a["plan"]["jobs"]), 2)
        self.spec["Anthropic"]["balance_fallback"] = True
        with self.assertRaises(ValueError):
            p.register(self.items, "a" * 64, self.spec)

    def test_budget_enforcement_receipt_and_no_retroactive_fill(self):
        p = self.p
        a = p.register(self.items, "a" * 64, self.spec)
        plan = a["plan"]
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            deliveries = {}
            for k, job in plan["jobs"].items():
                raw = p.encode(
                    {
                        "job": k,
                        "provider": job["provider"],
                        "input_sha256": job["input_sha256"],
                        "snapshot": "revision-one",
                        "model": self.spec[job["provider"]]["model"],
                        "harness_sha256": "e" * 64,
                        "seconds": 1,
                        "tokens": 70000 if job["provider"] == "Anthropic" else 5,
                        "turns": 1,
                        "tools": 0,
                        "extra_spend": 0,
                        "status": "ok",
                        "source": "function solve(x){return x}",
                    }
                )
                (root / (k + ".json")).write_bytes(raw)
                deliveries[k] = p.sha(raw)
            s = p.report(plan, a["sha256"], self.items, deliveries, root)
            self.assertEqual(s["by_provider"]["Anthropic"]["passed"], 0)
            self.assertEqual(s["by_provider"]["OpenAI"]["passed"], 1)
            self.assertEqual(len(s["pairs"]), 1)
            self.assertIsNone(s["by_provider"]["GLM"]["passed"])
            (root / (k + ".json")).write_text("{}")
            with self.assertRaises(ValueError):
                p.report(plan, a["sha256"], self.items, deliveries, root)

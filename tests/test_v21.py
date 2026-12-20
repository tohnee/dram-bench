import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from v19 import entry
from v20.source import ROOT, digest, load, seal
from v21 import audit, collect, evidence, external, resume, score
from v21.plan import DATA, SLOTS, split


class FirstAnswer(unittest.TestCase):
    def test_reject_malformed_and_extra_keys(self):
        job = "first-000"
        ids = load(DATA / "index.json")[job]
        k = ids[0]
        for t in (
            '{"f":2}',
            f'{{"{k}":2,"{k}":3}}',
            f'{{"{k}":true}}',
            f'{{"{k}":0}}',
            f'{{"{k}":1.1}}',
            f'{{"{k}":NaN}}',
        ):
            with self.assertRaises(ValueError):
                evidence.numeric(t, job, ids)
        self.assertEqual(evidence.numeric(f'{{"{k}":-1}}', job, ids), {k: -1})
        with self.assertRaises(ValueError):
            evidence.numeric("{}", "first-all", ids)

    def test_missing_and_false_allow(self):
        z = load(ROOT / "data/v20/boundaries.json")
        k = next(k for k, t in z["labels"].items() if t == -1)
        result, covered, good = score.ticks({k: z["after"][k] + 1})
        self.assertEqual(
            (result["false_allow"], len(covered), len(good), result["missing"]),
            (1, 1, 0, 99),
        )
        self.assertFalse(result["complete_paper"])
        with self.assertRaises(ValueError):
            score.ticks({k: False})

    def test_one_call_in_each_context(self):
        idx = load(DATA / "index.json")
        for lane in ("foundation", "theory", "engineering"):
            ids = {x["id"] for x in entry.packet(lane, split(lane))["cases"]}
            places = {
                k: j
                for j, keys in idx.items()
                if j.startswith(lane + "-")
                for k in keys
            }
            self.assertEqual(set(places), ids)
            if lane != "foundation":
                for a, b in score.bundles(entry.selection(lane, split(lane))):
                    self.assertNotEqual(places[a["id"]], places[b["id"]])
        self.assertEqual(len(list(evidence.template())), 540)
        self.assertEqual(len(idx["first-all"]), 100)

    def test_paired_scoring_not_partial_credit(self):
        rows = entry.selection("theory", "challenge")
        a, b = score.bundles(rows)[0]
        r = score.specialist("theory", {a["id"]: a["y"]})[0]
        self.assertEqual((r["exact"], r["complete"], r["valid_pairs"]), (1, 0, 0))
        study = score.specialist("theory", {a["id"]: a["y"], b["id"]: b["y"]})
        self.assertEqual(study[0]["complete"], 1)

    def test_usage_not_reasoning_text(self):
        raw = {
            "model": "deepseek-flash",
            "id": "s",
            "usage": {
                "prompt_tokens": 1,
                "completion_tokens": 3,
                "total_tokens": 4,
                "completion_tokens_details": {"reasoning_tokens": 3},
            },
            "choices": [
                {
                    "finish_reason": "length",
                    "message": {
                        "role": "assistant",
                        "reasoning_content": "never persist",
                    },
                }
            ],
        }
        r = collect.extract("deepseek", raw)
        self.assertEqual(r["status"], "incomplete")
        self.assertNotIn("never persist", json.dumps(r))
        raw["usage"]["total_tokens"] = 3
        with self.assertRaises(ValueError):
            collect.extract("deepseek", raw)
        raw["usage"]["total_tokens"] = 4
        raw["choices"][0]["message"]["tool_calls"] = [{}]
        with self.assertRaises(ValueError):
            collect.extract("deepseek", raw)
        raw["model"] = "different"
        with self.assertRaises(ValueError):
            collect.extract("deepseek", raw)

    def test_no_retry_on_answer_or_ambiguous_request(self):
        job, msg = "demo", "message"
        p = {"budget": {"seconds": 240}, "jobs": {job: digest(msg)}}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            rejected = {
                "status": "rejected",
                "http": 429,
                "error": "exceeded_current_quota_error",
                "seconds": 1,
            }
            with patch.object(collect, "credential", return_value="test"), patch.object(
                collect,
                "post",
                side_effect=[rejected, {"status": "timeout", "seconds": 240}],
            ) as post:
                self.assertEqual(
                    collect.dispatch("kimi", path, job, msg, p), "rejected"
                )
                self.assertEqual(resume.status(path, job, p, msg), "unaccepted")
                self.assertEqual(collect.dispatch("kimi", path, job, msg, p), "timeout")
                self.assertEqual(resume.status(path, job, p, msg), "closed")
                self.assertEqual(collect.dispatch("kimi", path, job, msg, p), "timeout")
                (path / "demo.01.response").unlink()
                self.assertEqual(resume.status(path, job, p, msg), "unresolved")
                with self.assertRaises(ValueError):
                    collect.dispatch("kimi", path, job, msg, p)
                self.assertEqual(post.call_count, 2)

    def test_quota_rejection_is_not_a_model_answer(self):
        x = {
            "mode": "specialist",
            "slot": "kimi",
            "origin": "v21",
            "status": "unaccepted",
            "response": None,
            "tokens": None,
            "seconds": None,
            "rejected": ["rejection"],
            "job": "theory-000",
            "model": SLOTS["kimi"],
        }
        q = evidence.protocol("specialist")
        x.update(prompt=q["jobs"][x["job"]], policy=seal(q))
        self.assertEqual(evidence.verify_row(x, []), {})
        with self.assertRaises(ValueError):
            evidence.verify_row(dict(x, submission="{}"), [])
        with self.assertRaises(ValueError):
            evidence.verify_row(dict(x, rejected=[]), [])

    def test_no_paid_fallback_for_astra(self):
        q = {
            "ordinaryUsageAllowed": True,
            "rateLimits": {
                "planType": "pro",
                "primary": {"usedPercent": 94, "windowDurationMins": 10080},
                "credits": {"hasCredits": False, "unlimited": False},
            },
        }
        self.assertTrue(collect.subscription(q))
        q["rateLimits"]["credits"]["hasCredits"] = True
        self.assertFalse(collect.subscription(q))
        q["rateLimits"]["credits"]["hasCredits"] = False
        q["rateLimits"]["primary"]["usedPercent"] = 95
        self.assertFalse(collect.subscription(q))


class Release(unittest.TestCase):
    def test_written_results_and_manifest(self):
        s = audit.check()
        self.assertEqual(s["first"], {"astra": 91, "deepseek": 89, "kimi": 91})
        self.assertEqual(s["historical"]["cut"], 441)
        self.assertEqual(s["historical"]["empty"], 409)
        self.assertEqual(s["enterprise"], "pending")
        self.assertEqual(len(s["unresolved"]), 2)

    def test_detect_grade_drift(self):
        old = audit.records("generation")
        versions = audit.records("versions")
        bad = next(r for r in old if r["finish"] == "length")
        bad["output"] -= 1
        with self.assertRaises(ValueError):
            external.verify(old, versions)

    def test_cap_replay_and_policy(self):
        old = audit.records("generation")
        caps = audit.records("caps")
        s = external.caps_report(old, caps)
        self.assertEqual((s["extra"], s["lost"]), (13, 0))
        self.assertEqual(
            [s["arms"][k]["binary_pass"] for k in ("base", "wide")], [1, 10]
        )
        caps[1]["prompt"] = "wrong"
        with self.assertRaises(ValueError):
            external.caps_report(old, caps)

    def test_reject_duplicate_and_unmatched_attempts(self):
        rows = audit.records("attempts")
        with self.assertRaises(ValueError):
            score.paper(rows + [rows[0]])
        with self.assertRaises(ValueError):
            score.paper(rows[1:])
        rows[0]["prompt"] = "changed"
        with self.assertRaises(ValueError):
            score.paper(rows)

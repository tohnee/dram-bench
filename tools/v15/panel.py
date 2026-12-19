"""v15 on existing covered subscriptions only. No dispatch during public replay."""

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from v6.seal import private
from v8 import blind, trial
from v11.core import digest, encode, output, read, require, sha
from v12.events import MODELS
from v14.panel import predict

from v15 import pack as inputs
from v15 import risk
from v15.pack import D, R

LOCK = D / "plan.json"


def fingerprint():
    files = [
        "tools/v15/" + f
        for f in ("risk.py", "field.py", "pack.py", "rig.py", "observe.sv", "panel.py")
    ]
    files += ["tools/v8/" + f + ".py" for f in ("worker", "trial", "blind", "evidence")]
    files += [
        "tools/v12/events.py",
        "tools/v12/panel.py",
        "tools/v12/statistics12.py",
        "tools/v7/panel.py",
        "tools/v6/seal.py",
        "tools/v11/core.py",
        "tools/v10/core.py",
        "data/v11/assets.json",
        "tools/v14/risk.py",
        "tools/v14/panel.py",
        "tools/v13/mixed.py",
        "tools/v13/assets.py",
        "tools/v6/field.py",
        "data/v6/field-lock.json",
        "data/v12/timing-openhbm.json",
        "data/v13/assets.json",
    ]
    return {f: digest(Path(f)) for f in files}


def plan(info, public):
    return {
        "version": "0.15.0",
        "files": fingerprint(),
        "prompts": {k: sha(risk.prompt(k).encode()) for k in risk.TASKS},
        "models": list(MODELS),
        "budget": trial.BUDGET,
        "reasoning": "medium",
        "mode": "single tool-free function; deterministic double execution; no retries",
        "order": [
            [k, MODELS[(i + j) % len(MODELS)]]
            for i, k in enumerate(risk.TASKS)
            for j in range(len(MODELS))
        ],
        "primary": "Brier loss macro within track by IP, PN or pattern. No pooled leaderboard.",
        "risk": "P <= 1/9 releases; correct release +1, miss -8, withhold 0. Costs 4/8/32/100. Also matched 25/50/75% coverage within each source, random ties in expectation.",
        "sensitivity": "Two-sided task-level paired sign flips on rounded Brier differences, Holm across 3 pairs. Exploratory.",
        "public_input_commitment": public,
        "seal": info,
        "live": 240,
        "unissued": 72,
        "extra_spend": 0,
        "provenance": "new paired controller simulations and exposed upstream records. Source marginals inspected before freeze; labels not provided for test sources.",
        "invalid": "abstain from scoring the whole track for missing, unstable or invalid submissions. Report separately.",
        "rankable": False,
        "enterprise": "pending",
    }


def freeze(root):
    info = read(root / "seal.json")
    for f in ("live", "reserve"):
        require(digest(root / (f + ".bin")) == info[f])
    require(
        info["bench"] == digest(inputs.rig.BENCH)
        and info["generator"] == digest(Path(inputs.__file__))
        and info["driver"] == digest(Path(inputs.rig.__file__))
    )
    return plan(info, inputs.commit(inputs.public()))


def check():
    spec = read(LOCK)
    require(spec == plan(spec["seal"], spec["public_input_commitment"]))
    return spec


def one(root, k, m):
    s = check()
    require([k, m] in s["order"] and digest(root / "plan.json") == digest(LOCK))
    require(not root.stat().st_mode & 0o077 and not (R / "scores.json").exists())
    trial.MODEL = m
    q = trial.quota()
    require(q["ordinaryUsageAllowed"] is True and q["model_available"] == m)
    a = q["rateLimits"]
    u = max(v["usedPercent"] for v in (a["primary"], a["secondary"]) if v)
    require(
        a["credits"]["hasCredits"] is False
        and not a["credits"]["unlimited"]
        and 0 <= u < 80
    )
    stem = str(root / f"{k}-{m}")
    blind.exclusive(
        Path(stem + ".request"),
        encode(
            {
                "model": m,
                "plan": digest(LOCK),
                "task": k,
                "ordinary": True,
                "has_credits": False,
                "below_80": True,
                "start": time.time_ns(),
            }
        ),
    )
    r = trial.call(risk.prompt(k))
    blind.exclusive(Path(stem + ".response"), encode(r))
    print(k, m, r["status"], r.get("tokens"), flush=True)


def collect(root):
    require(not list(root.iterdir()) and not root.stat().st_mode & 0o077)
    plan = check()
    blind.exclusive(root / "plan.json", LOCK.read_bytes())
    for key in risk.TASKS:
        args = [
            [sys.executable, "-m", "v15.panel", "one", str(root), k, m]
            for k, m in plan["order"]
            if k == key
        ]
        with ThreadPoolExecutor(3) as pool:
            jobs = [
                pool.submit(subprocess.run, a, timeout=310, check=False) for a in args
            ]
            require(all(f.result().returncode == 0 for f in jobs))


def score(root):
    require(check() == freeze(root))
    rows = inputs.public() | {"rtl": inputs.live(root)}
    calls = root / "calls"
    require(digest(calls / "plan.json") == digest(LOCK))
    report = {
        "plan": digest(LOCK),
        "controls": {},
        "models": {m: {} for m in MODELS},
        "field": inputs.field.cohort(read(inputs.field.CACHE))[1],
    }
    for k, r in rows.items():
        report["controls"][k] = {
            a: risk.metrics(k, r, pr)
            for a, pr in {
                "rule": [risk.base(k, v["x"]) for v in r],
                "hold": [[1] * len(v["y"]) for v in r],
                "release": [[0] * len(v["y"]) for v in r],
                "neutral": [[0.5] * len(v["y"]) for v in r],
            }.items()
        }
    for k, m in read(LOCK)["order"]:
        stem = str(calls / f"{k}-{m}")
        path = Path(stem + ".response")
        result = {"status": "missing"}
        if path.exists():
            req, res = read(Path(stem + ".request")), read(path)
            require(
                req["model"] == m and req["task"] == k and req["plan"] == digest(LOCK)
            )
            result = {
                "status": res["status"],
                "request": req,
                "seconds": res["seconds"],
                "tokens": res.get("tokens"),
                "receipt": sha(encode([req, res])),
            }
            if res["status"] == "ok":
                v = predict(rows[k], res["text"])
                result["source"] = sha(res["text"].encode())
                if v is None:
                    result["status"] = "invalid_prediction"
                else:
                    result["metrics"] = risk.metrics(k, rows[k], v)
                    result["prediction_hash"] = sha(encode(v))
                    if k == "maps":
                        result["predictions"] = v
        report["models"][m][k] = result
    report["paired"] = risk.paired(report["models"])
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "op", choices=["freeze", "one", "collect", "score", "prompt", "candidate"]
    )
    cli.add_argument("target")
    cli.add_argument("args", nargs="*")
    a = cli.parse_args()
    os.umask(0o077)
    if a.op == "prompt":
        print(risk.prompt(a.target))
    elif a.op == "candidate":
        cases = inputs.public()[a.target]
        preds = predict(cases, Path(a.args[0]).read_text())
        output(risk.metrics(a.target, cases, preds) if preds is not None else None)
    else:
        root = private(a.target)
        if a.op == "freeze":
            output(freeze(root))
        if a.op == "one":
            one(root, *a.args)
        if a.op == "collect":
            require(freeze(root.parent) == check())
            collect(root)
        if a.op == "score":
            output(score(root))

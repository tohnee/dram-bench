"""Frozen policy evaluation. The collector has no access path to decrypted instances."""

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from v6.seal import private, unique
from v8 import blind, trial
from v8.evidence import unpack
from v11.core import digest, encode, output, read, require, sha
from v12.events import MODELS
from v12.panel import executable

from v13 import acquire, situations
from v13 import policy as p

D = Path("data/v13")
R = Path("results/v13")
LOCK = D / "protocol.json"
COUNTS = {"rescue": 32, "route": 48, "design": 36}
BASE = Path("results/v12/panel.json")


def fingerprint():
    paths = [
        "tools/v8/trial.py",
        "tools/v8/worker.py",
        "tools/v8/blind.py",
        "tools/v8/evidence.py",
        "tools/v12/events.py",
        "tools/v12/panel.py",
        "tools/v12/timing.py",
        "tools/v13/measure.c",
        "results/v13/timing.json",
        str(BASE),
    ]
    paths += [
        f"tools/v13/{n}.py"
        for n in ("panel", "policy", "situations", "acquire", "timing")
    ]
    return {f: digest(Path(f)) for f in paths}


def admit(records):
    d = {
        k: records[k]["status"] == "ok"
        and len(records[k]["points"]) == 48
        and all(type(x) is int and x == 1 for x in records[k]["points"])
        for k in ("repair", "refresh")
    }
    return {"checks": d, "passed": all(d.values()), "weight": 0}


def protocol(root):
    gate = {m: admit(rows) for m, rows in read(BASE)["models"].items()}
    require(set(gate) == set(MODELS) and all(g["passed"] for g in gate.values()))
    capture = read(root / "capture.json")
    require(
        capture["driver"] == digest(Path(acquire.__file__))
        and capture["c"] == digest(acquire.C)
    )
    return {
        "version": "0.13.0",
        "files": fingerprint(),
        "models": list(MODELS),
        "budget": trial.BUDGET,
        "reasoning": "medium",
        "carry_forward_qualification": gate,
        "gate_basis": "same requested IDs and profiles only, not evidence of immutable backend snapshots",
        "order": [
            [k, MODELS[(i + j) % 3]] for i, k in enumerate(p.TASKS) for j in range(3)
        ],
        "tasks": {
            k: {"n": COUNTS[k], "prompt": sha(p.prompt(k).encode())} for k in p.TASKS
        },
        "packets": {
            k: digest(root / (k + ".bin"))
            for k in ("live", "future", "cases", "reserve")
        },
        "capture": capture,
        "unissued": {"rescue": 8, "route": 12, "design": 9},
        "primary": "Three paired utility means reported separately. No ranking. Same task inputs are nested in one submitted policy.",
        "diagnostic": "Within-task case differences only. Sign flip on three paired task differences; Holm on three comparisons. One host. Not independent industrial events.",
        "invalid": "Invalid or non-repeatable action: task penalty. Missing invocation: null. No retry or replacement.",
        "execution": {"quickjs_ms": 50, "MiB": 8, "double_run": True},
        "rankable": False,
        "enterprise": "pending",
        "cross_vendor_pairs": 0,
    }


def prepare(root):
    spec = read(LOCK)
    require(spec == protocol(root))

    def packet(key):
        return unpack(
            root / (key + ".bin"), root / (key + ".key"), spec["packets"][key]
        )

    x = packet("cases")
    rows = json.loads(x["bundle.json"], object_pairs_hook=unique)
    require(encode(rows) == encode(situations.make(x["seed"].decode(), 12)))
    live = json.loads(packet("live")["raw.json"], object_pairs_hook=unique)
    rows["rescue"] = [dict(acquire.decode(r), group="one_host") for r in live]
    require({k: len(v) for k, v in rows.items()} == COUNTS)
    require(
        len({sha(encode(v["initial"])) for group in rows.values() for v in group})
        == sum(COUNTS.values())
    )
    return rows


def one(root, k, m):
    spec = read(LOCK)
    require(
        [k, m] in spec["order"]
        and (root / "plan.json").read_bytes() == LOCK.read_bytes()
    )
    require(spec["files"] == fingerprint() and spec["budget"] == trial.BUDGET)
    require(spec["tasks"][k]["prompt"] == sha(p.prompt(k).encode()) and m in MODELS)
    trial.MODEL = m
    check = trial.quota()
    require(check["ordinaryUsageAllowed"] and check["model_available"] == m)
    limits = check["rateLimits"]
    states = [s["usedPercent"] for s in (limits["primary"], limits["secondary"]) if s]
    require(states and max(states) < 80 and limits["credits"]["hasCredits"] is False)
    start = time.time_ns()
    request = {
        "model": m,
        "track": k,
        "started": start,
        "ordinary": True,
        "no_credits": True,
        "under_limit": True,
        "plan": digest(LOCK),
    }
    base = root / f"{k}-{m}.run"
    blind.exclusive(base.with_suffix(".request"), encode(request))
    result = trial.call(p.prompt(k))
    blind.exclusive(base.with_suffix(".response"), encode(result))
    print(k, m, result["status"], flush=True)


def collect(root):
    require(
        root.is_dir() and not list(root.iterdir()) and not root.stat().st_mode & 0o077
    )
    require(read(LOCK)["models"] == list(MODELS))
    blind.exclusive(root / "plan.json", LOCK.read_bytes())
    for k in p.TASKS:
        args = [
            [sys.executable, "-m", "v13.panel", "one", str(root), t, m]
            for t, m in read(LOCK)["order"]
            if t == k
        ]
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            jobs = [
                pool.submit(subprocess.run, a, timeout=305, check=False) for a in args
            ]
            require(all(v.result().returncode == 0 for v in jobs))


def grade(k, rows, src):
    try:
        code = executable(src)
    except ValueError:
        code = None

    def call(x):
        if code is None:
            return None
        a, b = (blind.guest(code, [x]) for _ in range(2))
        if "outputs" not in a or "outputs" not in b:
            return None
        try:
            if encode(a) == encode(b):
                return a["outputs"][0]
        except (TypeError, ValueError, OverflowError):
            return None
        return None

    if k == "design":
        return [p.score_tree(x["initial"], call(x["initial"])) for x in rows]
    return [p.episode(k, row, call) for row in rows]


def control(k, row):
    if k == "design":
        opt, t = p.design_dp(row["initial"])
        require(abs(opt - p.score_tree(row["initial"], t)["utility"]) < 1e-6)
        _, tree = p.design_dp(row["initial"], 1)
        base = p.score_tree(row["initial"], tree)
    else:
        if k == "rescue":
            opt = p.live_bound(row)
        else:
            opt = p.route_dp(dict(row["initial"], history=[]))[0]
        base = p.episode(k, row, p.live_rule if k == "rescue" else p.route_rule)
    return {"group": row["group"], "reference": round(opt, 8), "baseline": base}


def controls(root):
    return {k: [control(k, row) for row in v] for k, v in prepare(root).items()}


def evaluate(root):
    rows = prepare(root)
    dest = root / "calls"
    require((dest / "plan.json").read_bytes() == LOCK.read_bytes())
    out = {m: {} for m in MODELS}
    for k, m in read(LOCK)["order"]:
        path = dest / f"{k}-{m}.run"
        if not path.with_suffix(".response").exists():
            out[m][k] = {"status": "missing"}
            continue
        q = read(path.with_suffix(".request"))
        a = read(path.with_suffix(".response"))
        require(q["plan"] == digest(LOCK) and q["model"] == m and q["track"] == k)
        record = {
            "status": a["status"],
            "seconds": a["seconds"],
            "tokens": a.get("tokens"),
            "request": q,
            "receipt": sha(encode([q, a])),
        }
        if a["status"] == "ok":
            record["source"] = sha(a["text"].encode())
            record["scores"] = grade(k, rows[k], a["text"])
        out[m][k] = record
    return {"plan": digest(LOCK), "models": out}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "op",
        choices=["freeze", "controls", "collect", "one", "prompt", "evaluate", "score"],
    )
    parser.add_argument("directory")
    parser.add_argument("args", nargs="*")
    a = parser.parse_args()
    os.umask(0o077)
    if a.op == "prompt":
        print(p.prompt(a.directory))
        sys.exit()
    root = private(a.directory)
    if a.op == "freeze":
        output(protocol(root))
    if a.op == "controls":
        output(controls(root))
    if a.op == "collect":
        collect(root)
    if a.op == "one":
        one(root, *a.args)
    if a.op == "evaluate":
        output(evaluate(root))
    if a.op == "score":
        k, path = a.args
        output(grade(k, prepare(root)[k], Path(path).read_text()))

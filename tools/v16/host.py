"""Prospective repeat on a single host. No elevated privileges or tuning."""

import secrets
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from statistics import median

from v8.blind import exclusive
from v11.core import encode, require, sha
from v14.capture import LOADS, SIZES, STRIDES, C
from v14.risk import base

from v16.metrics import host_metrics
from v16.trial16 import check

FACTORS = (1.5, 2.5, 4.0)


def observe(exe, x, levels):
    text = "".join(
        f"{x['mib']} {x['stride']} {w} {secrets.randbelow(2**31 - 1) + 1}\n"
        for w in levels
    )
    out = subprocess.run(
        [exe], input=text, text=True, capture_output=True, check=True, timeout=50
    )
    obs = [list(map(int, t.split())) for t in out.stdout.splitlines()]
    require(
        all(
            ns > 0 and err >= 0 and laps >= w
            for w, (ns, err, laps) in zip(levels, obs, strict=True)
        )
    )
    return [t[:2] for t in obs]


def run(root, acquire):
    random = secrets.SystemRandom()
    layouts = []
    for m in SIZES:
        for s in STRIDES:
            for w, f in zip(random.sample(LOADS, 3), FACTORS, strict=True):
                layouts.append(
                    {
                        "mib": m,
                        "stride": s,
                        "workers": w,
                        "factor": f,
                        "kind": "traffic",
                    }
                )
    random.shuffle(layouts)
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "copy"
        subprocess.run(["cc", "-O2", "-std=c11", "-pthread", C, "-o", exe], check=True)
        for x in layouts:
            ls = random.sample([0, 1] * 3, 6)
            measurements = observe(exe, x, ls)
            for n, k in enumerate(("solo", "one")):
                x[k] = [v for v, l in zip(measurements, ls, strict=True) if l == n]
        rows = [{"x": x, "y": [0]} for x in layouts]
        votes = acquire(rows)
        votes["linear"] = [base("traffic", x) for x in layouts]
        decisions = {
            "plan": check(),
            "inputs": layouts,
            "votes": votes,
            "issued": time.time_ns(),
        }
        exclusive(root / "decisions.json", encode(decisions))
        out = {
            "decisions": decisions,
            "pin": sha(encode(decisions)),
            "start": time.time_ns(),
            "windows": [],
        }
        for _ in range(3):
            window = [None] * len(layouts)
            for i in random.sample(range(len(layouts)), len(layouts)):
                x = layouts[i]
                window[i] = observe(exe, x, [x["workers"]] * 5)
            out["windows"].append(window)
        out["end"] = time.time_ns()
        exclusive(root / "measured.json", encode(out))
        return out


def replay(out):
    d = out["decisions"]
    require(
        d["plan"] == check()
        and d["issued"] < out["start"] < out["end"]
        and sha(encode(d)) == out["pin"]
    )
    inp = d["inputs"]
    require(len(inp) == 36 and len(out["windows"]) == 3)
    for k, values in (("workers", LOADS), ("factor", FACTORS)):
        require(
            Counter((x["mib"], x["stride"], x[k]) for x in inp)
            == Counter((m, s, v) for m in SIZES for s in STRIDES for v in values)
        )
    require(d["votes"]["linear"] == [base("traffic", x) for x in inp])
    rounds = []
    errors = 0
    for batch in out["windows"]:
        y = []
        for x, results in zip(inp, batch, strict=True):
            require(
                len(results) == 5
                and len(x["solo"]) == len(x["one"]) == 3
                and x["kind"] == "traffic"
            )
            all_obs = results + x["solo"] + x["one"]
            require(
                all(
                    type(ns) is type(err) is int and ns > 0 and err >= 0
                    for ns, err in all_obs
                )
            )
            threshold = x["factor"] * median(t[0] for t in x["solo"])
            error = any(t[1] > 0 for t in all_obs)
            errors += error
            y.append(int(error or sum(t[0] > threshold for t in results) >= 2))
        rounds.append(y)
    return {
        "unsafe": [sum(y) for y in rounds],
        "flips": sum(len(set(t)) > 1 for t in zip(*rounds, strict=True)),
        "integrity_windows": errors,
        "methods": {
            k: host_metrics(v, rounds) if v is not None else None
            for k, v in d["votes"].items()
        },
    }

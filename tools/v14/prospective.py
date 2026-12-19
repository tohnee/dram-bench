"""Prospective sensitivity after observing ceiling effects. No new generations or reserve reads."""

import argparse
import os
import secrets
import subprocess
import time
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from v6.seal import private
from v8.blind import exclusive
from v11.core import digest, encode, output, read, require, sha

from v14 import panel, risk
from v14.capture import LOADS, SIZES, STRIDES, C
from v14.inputs import D, R

PLAN = D / "prospective.json"
OBS = R / "prospective.json"


def spec():
    return {
        "script": digest(Path(__file__)),
        "primary": digest(R / "scores.json"),
        "origin": digest(panel.LOCK),
        "kernel": digest(C),
        "factors": [1.5, 2, 2.5, 3, 4, 5],
        "n": 72,
        "repeats": 2,
        "rule": "First and later five-run windows, no averaging. Verify all actions before stress. Include all gates and record losses separately.",
        "exposure": "After primary scores. Same host. Frozen functions, no reserves.",
    }


def run(root):
    require(read(PLAN) == spec() and not OBS.exists())
    calls = root / "calls"
    root = root / "prospective"
    root.mkdir(mode=0o700)
    rnd = secrets.SystemRandom()
    plan = [
        (m, s, w, f)
        for m in SIZES
        for s in STRIDES
        for i, w in enumerate(LOADS)
        for f in spec()["factors"][i::3]
    ]
    # Rotate worker assignments within each size/stride to reduce confounding.
    for j in range(0, len(plan), 6):
        counts = [2, 3, 4] * 2
        rnd.shuffle(counts)
        for i in range(6):
            m, s, w, f = plan[j + i]
            plan[j + i] = (m, s, counts[i], f)
    rnd.shuffle(plan)
    require(len(plan) == spec()["n"])
    history = []
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "traffic"
        subprocess.run(
            ["cc", "-O2", "-std=c11", "-Wall", "-Werror", "-pthread", C, "-o", exe],
            check=True,
        )

        def measure(m, s, ls):
            inp = "".join(f"{m} {s} {w} {rnd.randint(1, 2**31 - 1)}\n" for w in ls)
            a = subprocess.run(
                [exe], input=inp, capture_output=True, text=True, timeout=60, check=True
            )
            out = [list(map(int, t.split())) for t in a.stdout.splitlines()]
            require(
                all(
                    ns > 0 and err >= 0 and laps >= w
                    for w, (ns, err, laps) in zip(ls, out, strict=True)
                )
            )
            history.append([inp, out])
            return [t[:2] for t in out]

        rows = []
        for m, s, w, f in plan:
            ls = [0, 1] * 3
            rnd.shuffle(ls)
            obs = measure(m, s, ls)
            rows.append(
                {
                    "x": {
                        "solo": [t for t, l in zip(obs, ls) if not l],
                        "one": [t for t, l in zip(obs, ls) if l],
                        "mib": m,
                        "stride": s,
                        "workers": w,
                        "factor": f,
                    },
                    "y": [0],
                    "group": "host",
                }
            )
        supplied = read(R / "scores.json")["models"]
        probs = {"rule": [risk.base("traffic", t["x"]) for t in rows]}
        for m in sorted(supplied):
            src = read(calls / ("traffic-" + m + ".response"))["text"]
            require(sha(src.encode()) == supplied[m]["traffic"]["source"])
            probs[m] = panel.predict(rows, src)
            require(probs[m] is not None)
        decisions = {
            "votes": probs,
            "plan": digest(PLAN),
            "committed": time.time_ns(),
            "input": sha(encode(rows)),
        }
        exclusive(root / "decisions.json", encode(decisions))
        start = time.time_ns()
        rounds = []
        for _ in range(spec()["repeats"]):
            seq = list(range(len(rows)))
            rnd.shuffle(seq)
            labels = [None] * len(rows)
            for i in seq:
                x = rows[i]["x"]
                fresh = measure(x["mib"], x["stride"], [x["workers"]] * 5)
                late = sum(
                    t > x["factor"] * median(a[0] for a in x["solo"]) for t, _ in fresh
                )
                err = sum(e for _, e in fresh + x["solo"] + x["one"])
                labels[i] = [late, err]
            rounds.append(labels)
        end = time.time_ns()
        exclusive(root / "history.json", encode(history))
        exclusive(
            OBS,
            encode(
                {
                    "start": start,
                    "end": end,
                    "record": digest(root / "history.json"),
                    "commitment": digest(root / "decisions.json"),
                    "decisions": decisions,
                    "rounds": rounds,
                }
            ),
        )


def replay():
    a = read(OBS)
    d = a["decisions"]
    require(
        spec() == read(PLAN)
        and d["plan"] == digest(PLAN)
        and sha(encode(d)) == a["commitment"]
        and d["committed"] < a["start"] < a["end"]
    )
    require(set(d["votes"]) == set(panel.MODELS) | {"rule"} and len(a["rounds"]) == 2)
    obs = []
    for batch in a["rounds"]:
        require(
            len(batch) == spec()["n"]
            and all(
                type(l) == type(e) == int and 0 <= l <= 5 and e >= 0 for l, e in batch
            )
        )
        obs.append([{"group": "host", "y": [int(l >= 2 or e > 0)]} for l, e in batch])
    return {
        "flips": sum(x != y for x, y in zip(*obs)),
        "integrity_failures_by_window": [sum(e > 0 for l, e in b) for b in a["rounds"]],
        "windows": [
            {k: risk.metrics("traffic", r, v) for k, v in d["votes"].items()}
            for r in obs
        ],
        "rankable": False,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--capture")
    cli.add_argument("--freeze", action="store_true")
    opt = cli.parse_args()
    if opt.freeze:
        output(spec())
    elif opt.capture:
        os.umask(0o077)
        run(private(opt.capture))
    else:
        output(replay())

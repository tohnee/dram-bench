"""Independent audit batch. Keep shuffled case IDs attached to every kernel call."""

import argparse
import os
import secrets
import subprocess
import tempfile
import time
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import median

from v6.seal import private, valid
from v8.blind import exclusive
from v11.core import digest, encode, output, read, require, sha

from v14 import panel, prospective, risk
from v14.capture import LOADS, SIZES, STRIDES, C
from v14.inputs import D, R

LOCK = D / "trace.json"
OBS = R / "trace.json"


def plan():
    return {
        "source": digest(Path(__file__)),
        "kernel": digest(C),
        "primary": digest(R / "scores.json"),
        "parent": digest(prospective.PLAN),
        "factors": prospective.spec()["factors"],
        "groups": 72,
        "windows": 2,
        "scope": "Additional fully indexed audit. Same task and policies as prospective run. Diagnostic only.",
    }


def inputs(rows):
    require(len(rows) == 72 and {r["id"] for r in rows} == set(range(72)))
    items = []
    for idx, r in enumerate(rows):
        require(
            idx == r["id"]
            and r["workers"] in LOADS
            and Counter(o[0] for o in r["data"]) == {0: 3, 1: 3}
        )
        require(all(t > 0 and e >= 0 and count >= w for w, t, e, count in r["data"]))
        x = {k: r[k] for k in ["stride", "factor", "mib", "workers"]}
        for k, name in enumerate(("solo", "one")):
            x[name] = [[t, e] for w, t, e, count in r["data"] if w == k]
        items.append({"x": x, "y": [0], "group": "host"})
    require(
        {(r["mib"], r["stride"], r["factor"]) for r in rows}
        == set(product(SIZES, STRIDES, plan()["factors"]))
    )
    require(
        set(Counter((r["mib"], r["stride"], r["workers"]) for r in rows).values())
        == {2}
    )
    return items


def collect(root):
    require(plan() == read(LOCK) and not OBS.exists())
    vault = root / "trace"
    vault.mkdir(mode=0o700)
    rng = secrets.SystemRandom()
    schedule = []
    for m, s in product(SIZES, STRIDES):
        loads = list(LOADS) * 2
        rng.shuffle(loads)
        for w, f in zip(loads, plan()["factors"], strict=True):
            schedule.append({"mib": m, "stride": s, "workers": w, "factor": f})
    rng.shuffle(schedule)
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "copy"
        subprocess.run(
            ["cc", "-O2", "-std=c11", "-Wall", "-Werror", "-pthread", C, "-o", exe],
            check=True,
        )

        def measure(case, workers):
            seeds = [rng.randint(1, 2**31 - 1) for _ in workers]
            raw = "".join(
                f"{case['mib']} {case['stride']} {w} {seed}\n"
                for w, seed in zip(workers, seeds)
            )
            started = time.time_ns()
            lines = subprocess.run(
                [exe], input=raw, capture_output=True, text=True, check=True, timeout=40
            ).stdout.splitlines()
            return {
                "data": [
                    [w, *map(int, line.split())]
                    for w, line in zip(workers, lines, strict=True)
                ],
                "seeds": seeds,
                "start": started,
                "end": time.time_ns(),
            }

        for i, case in enumerate(schedule):
            workers = [0, 1] * 3
            rng.shuffle(workers)
            case.update(id=i, **measure(case, workers))
        items = inputs(schedule)
        votes = {"rule": [risk.base("traffic", r["x"]) for r in items]}
        for m, a in read(R / "scores.json")["models"].items():
            src = read(root / "calls" / ("traffic-" + m + ".response"))["text"]
            require(sha(src.encode()) == a["traffic"]["source"])
            votes[m] = panel.predict(items, src)
            require(votes[m] is not None)
        pre = {
            "votes": votes,
            "lock": digest(LOCK),
            "inputs": sha(encode(schedule)),
            "committed": time.time_ns(),
        }
        exclusive(vault / "pre.json", encode(pre))
        records = []
        for k in [0, 1]:
            order = list(range(72))
            rng.shuffle(order)
            for i in order:
                case = schedule[i]
                records.append(
                    {"id": i, "window": k, **measure(case, [case["workers"]] * 5)}
                )
        exclusive(
            vault / "raw.json", encode({"baseline": schedule, "records": records})
        )
    return projection(root)


def projection(root):
    base = root / "trace"
    pre = read(base / "pre.json")
    obj = read(base / "raw.json")
    rows = obj["baseline"]
    samples = inputs(rows)
    require(
        pre["inputs"] == sha(encode(rows))
        and all(b["end"] < pre["committed"] for b in rows)
    )
    require(pre["votes"]["rule"] == [risk.base("traffic", r["x"]) for r in samples])
    emitted = []
    last = pre["committed"]
    for seq, r in enumerate(obj["records"]):
        i = r["id"]
        require(r["window"] == seq // 72 and last <= r["start"] < r["end"])
        last = r["end"]
        x = samples[i]["x"]
        require(
            len(r["data"]) == 5
            and all(
                w == x["workers"] and t > 0 and e >= 0 and count >= w
                for w, t, e, count in r["data"]
            )
        )
        duration = [t for w, t, e, count in r["data"]]
        err = sum(e for w, t, e, count in rows[i]["data"] + r["data"])
        emitted.append(
            [
                r["window"],
                i,
                median(t for t, _ in x["solo"]),
                x["factor"],
                duration,
                err,
            ]
        )
    return {
        "pre": pre,
        "commitment": digest(base / "pre.json"),
        "raw": digest(base / "raw.json"),
        "records": emitted,
    }


def grade(packet):
    pre = packet["pre"]
    require(
        read(LOCK) == plan()
        and valid(packet["raw"])
        and sha(encode(pre)) == packet["commitment"]
        and pre["lock"] == digest(LOCK)
    )
    require(set(pre["votes"]) == set(panel.MODELS) | {"rule"})
    obs = [{}, {}]
    base = {}
    for seq, (w, i, solo, f, ts, e) in enumerate(packet["records"]):
        require(
            type(w) == type(i) == type(e) == int
            and 0 <= w == seq // 72 < 2
            and 0 <= i < 72
            and i not in obs[w]
        )
        require(
            type(solo) == int
            and solo > 0
            and f in plan()["factors"]
            and e >= 0
            and len(ts) == 5
            and all(type(t) == int and t > 0 for t in ts)
        )
        require(base.setdefault(i, (solo, f)) == (solo, f))
        label = int(e > 0 or sum(t > solo * f for t in ts) >= 2)
        obs[w][i] = {"group": "host", "y": [label]}
    require(len(obs[0]) == len(obs[1]) == 72)
    return {
        "n": 72,
        "flips": sum(obs[0][i] != obs[1][i] for i in range(72)),
        "failed_checks": sum(bool(v[-1]) for v in packet["records"]),
        "windows": [
            {
                m: risk.metrics("traffic", [b[i] for i in range(72)], p)["counts"]
                for m, p in pre["votes"].items()
            }
            for b in obs
        ],
        "rankable": False,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--capture")
    cli.add_argument("--verify")
    cli.add_argument("--freeze", action="store_true")
    args = cli.parse_args()
    if args.freeze:
        output(plan())
    elif args.capture:
        os.umask(0o077)
        obj = collect(private(args.capture))
        grade(obj)
        exclusive(OBS, encode(obj))
    else:
        obj = read(OBS)
        if args.verify:
            require(obj == projection(private(args.verify)))
        output(grade(obj))

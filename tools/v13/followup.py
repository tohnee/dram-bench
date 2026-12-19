"""Prospective post-hoc stress on the same host. Commit seed and schedule before measuring."""

import argparse
import random
import subprocess
import time
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from v6.seal import private
from v11.core import digest, encode, output, read, require, sha
from v12.events import MODELS

from v13.acquire import C, decode
from v13.panel import D, R, grade
from v13.policy import episode, live_bound, live_rule

LOCK = D / "followup.json"
RAW = R / "host.json"


def schedule(seed):
    rng = random.Random(seed)
    result = []
    for i in range(60):
        size = rng.choice([32, 48, 64])
        a = [(size, 1)]
        # All alternatives preserve a nontrivial footprint. No 1 MiB shortcut.
        a += rng.sample(
            [(s, c) for s in [size, size // 2, size // 4] for c in (2, 4, 8, 16)], 6
        )
        prices = [rng.randint(3, 45) for _ in range(6)]
        order = [
            [j, i, rng.randrange(1, 2**32)]
            for j in range(8)
            for i in rng.sample(range(7), 7)
        ]
        result.append(
            {
                "config": [list(t) for t in a],
                "fees": prices,
                "target": [5, 9, 13, 17, 21][i % 5],
                "order": order,
            }
        )
    return result


def plan():
    models = read(R / "panel.json")["models"]
    hashes = {m: models[m]["rescue"]["source"] for m in MODELS}
    seed = sha(encode(hashes))
    return {
        "seed": seed,
        "source": hashes,
        "design": sha(encode(schedule(seed))),
        "n": 60,
        "c": digest(C),
        "runner": digest(Path(__file__)),
        "endpoint": "Same utility and costs. All runs. No omission for infeasibility. No new model requests.",
        "post_hoc": True,
        "independent_hosts_added": 0,
    }


def capture():
    require(not RAW.exists())
    runs = []
    with TemporaryDirectory() as tmp:
        binary = Path(tmp) / "host"
        subprocess.run(["cc", "-std=c11", "-O2", C, "-o", binary], check=True)
        for i, case in enumerate(schedule(read(LOCK)["seed"])):
            inputs = "".join(
                f"{case['config'][idx][0]} {case['config'][idx][1]} {seed}\n"
                for _, idx, seed in case["order"]
            )
            start = time.time_ns()
            a = subprocess.run(
                [binary],
                input=inputs,
                text=True,
                capture_output=True,
                check=True,
                timeout=40,
            )
            runs.append(
                {
                    "start": start,
                    "end": time.time_ns(),
                    "times": list(map(int, a.stdout.split())),
                }
            )
            if i % 10 == 9:
                print(i + 1, flush=True)
    with RAW.open("xb") as f:
        f.write(encode(runs) + b"\n")


def episodes():
    cases = []
    for item, record in zip(schedule(read(LOCK)["seed"]), read(RAW), strict=True):
        order = item.pop("order")
        runs = [x + [t] for x, t in zip(order, record["times"], strict=True)]
        case = decode(dict(**item, begin=record["start"], end=record["end"], runs=runs))
        cases.append(case)
    return cases


def play(rows, src):
    votes = grade("rescue", rows, src)
    return votes


def extract(root):
    saved = private(root)
    out = {}
    samples = episodes()
    for m, h in read(LOCK)["source"].items():
        src = read(saved / f"rescue-{m}.response")["text"]
        require(sha(src.encode()) == h)
        out[m] = play(samples, src)
    return out


def summarize(rows):
    return {
        "utility": round(mean(r["utility"] for r in rows), 5),
        "probes": round(mean(r["probes"] for r in rows), 5),
        "counts": {
            k: sum(r["outcome"] == k for r in rows)
            for k in ("recovered", "relapse", "invalid", "defer")
        },
    }


def report():
    d = read(R / "followup-scores.json")
    require(set(d) == set(MODELS))
    rows = episodes()
    baseline = [episode("rescue", r, live_rule) for r in rows]
    bound = list(map(live_bound, rows))
    for z in [*d.values(), baseline]:
        require(
            len(z) == len(rows)
            and all(
                0 <= v["probes"] <= 3
                and v["spent"] == 4 * v["probes"]
                and -132 <= v["utility"] <= b
                for v, b in zip(z, bound)
            )
        )
        require(sum(summarize(z)["counts"].values()) == len(rows))
    return {
        "hosts": 1,
        "post_hoc": True,
        "n": len(rows),
        "feasible": sum(t > 0 for t in bound),
        "oracle_mean": mean(bound),
        "rule": summarize(baseline),
        "models": {m: summarize(s) for m, s in d.items()},
        "spread": sum(len({r["utility"] for r in x}) > 1 for x in zip(*d.values())),
        "plan": digest(LOCK),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--freeze", action="store_true")
    modes.add_argument("--capture", action="store_true")
    modes.add_argument("--calls", type=Path)
    modes.add_argument("--candidate", type=Path)
    opt = parser.parse_args()
    if opt.freeze:
        output(plan())
    else:
        require(plan() == read(LOCK))
        if opt.capture:
            capture()
        elif opt.calls:
            output(extract(opt.calls))
        elif opt.candidate:
            output(summarize(play(episodes(), opt.candidate.read_text())))
        else:
            output(report())

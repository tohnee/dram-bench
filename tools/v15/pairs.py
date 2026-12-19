"""Pre-score transfer diagnostic for frozen RTL functions. No model calls, no reserve access."""

import json
import os
import secrets
import sys
from pathlib import Path

from v6.seal import private
from v8 import evidence
from v11.core import digest, encode, output, read, require, sha

from v15 import pack, panel, rig, risk

PLAN = pack.D / "pairs.json"


def design():
    q = secrets.SystemRandom()
    samples = []
    used = set(map(tuple, rig.public()))
    for k in range(3):
        for i in range(36):
            edge = i < 24
            while True:
                if k == 0:
                    a = q.randint(23, 46)
                    c = a + 10 if edge else a + q.choice([7, 14, 16])
                    row = [
                        0,
                        a,
                        c,
                        a + q.randint(3, 9),
                        a + q.randint(12, 24),
                        q.randrange(2),
                    ]
                    second = [*row]
                    second[2] += 1
                elif k == 1:
                    # Tick zero pop of an empty FIFO. Primary generator never sets bit zero.
                    t = q.randint(10, 18)
                    arrivals = (1 << t) | (255 if edge else 127)
                    u = q.randint(1, 126)
                    row = [1, arrivals ^ u, u, 1 + (1 << (t - 1)), 0, 0]
                    second = [*row]
                    second[3] = 1 + (1 << t)
                else:
                    # Use a stride of one, not present in the primary sets.
                    f = 1
                    row = [
                        2,
                        767 if edge else q.choice([765, 766, 768, 769]),
                        0,
                        q.randint(120, 740),
                        f,
                        0,
                    ]
                    second = [*row]
                    second[2] = 1

                def key(p, k=k):
                    return (*p[:3], p[3] % 1023, *p[4:]) if k == 2 else tuple(p)

                if key(row) not in used and key(second) not in used:
                    break
            used.update([key(row), key(second)])
            pair = [row, second]
            q.shuffle(pair)
            samples.append(pair)
    q.shuffle(samples)
    return [p for pair in samples for p in pair]


def score_pairs(rows, pred):
    result = {}
    for name in rig.GROUPS:
        v = [
            (r["y"][0], p[0])
            for r, p in zip(rows, pred, strict=True)
            if r["group"] == name
        ]
        require(len(v) == 72)
        changed = both = ordered = controls = correct = unsafe = 0
        for (a, p), (b, q) in zip(v[::2], v[1::2], strict=True):
            ok = (p > 1 / 9) == a and (q > 1 / 9) == b
            if a != b:
                changed += 1
                both += ok
                ordered += (a - b) * (p - q) > 0
                unsafe += (p if a else q) <= 1 / 9
            else:
                controls += 1
                correct += ok
        result[name] = {
            "changed": changed,
            "both_actions_correct": both,
            "rank_strict": ordered,
            "unsafe_released": unsafe,
            "controls": controls,
            "controls_both_correct": correct,
        }
    return result


def plan(root):
    calls = root / "calls"
    return {
        "primary": digest(panel.LOCK),
        "script": digest(Path(__file__)),
        "paired": digest(root / "pairs.bin"),
        "sources": {m: digest(calls / f"rtl-{m}.response") for m in panel.MODELS},
        "design": "36 paired interventions per block; evaluate changes and controls separately. Strict ordering and two actions at p<=1/9.",
        "additional_requests": 0,
        "rankable": False,
    }


def freeze(root):
    require(
        not PLAN.exists() and not (pack.R / "scores.json").exists() and panel.check()
    )
    samples = design()
    live = pack.live(root)
    prior = {(r["x"]["kind"], *r["x"]["query"]) for r in live}
    prior.update((r["x"]["kind"], *u) for r in live for u, _ in r["x"]["train"])
    require(not any((rig.GROUPS[p[0]], *p[1:]) in prior for p in samples))
    obs = rig.measure(samples)
    require(obs == rig.measure(samples, True))
    evidence.lock_files(
        {"cases.json": encode(obs)}, root / "pairs.bin", root / "pairs.key"
    )
    output(plan(root))


def run(root):
    spec = read(PLAN)
    require(panel.check() and spec == plan(root))
    case = json.loads(
        evidence.unpack(root / "pairs.bin", root / "pairs.key", spec["paired"])[
            "cases.json"
        ]
    )
    context = {r["group"]: r["x"]["train"] for r in pack.live(root)}
    rows = []
    for record in case:
        kind, *x = record["pins"]
        group = rig.GROUPS[kind]
        rows.append(
            {
                "x": {"train": context[group], "query": x, "kind": group},
                "group": group,
                "y": [record["fail"]],
            }
        )
    result = {"plan": digest(PLAN), "models": {}, "n": len(rows)}
    for m in panel.MODELS:
        r = read(root / "calls" / f"rtl-{m}.response")
        v = panel.predict(rows, r["text"]) if r["status"] == "ok" else None
        result["models"][m] = (
            {"status": "invalid"}
            if v is None
            else {
                "status": "ok",
                "source": sha(r["text"].encode()),
                "prediction_hash": sha(encode(v)),
                "scores": score_pairs(rows, v),
                "diagnostic": risk.metrics("rtl", rows, v),
            }
        )
    output(result)


if __name__ == "__main__":
    os.umask(0o077)
    {"freeze": freeze, "run": run}[sys.argv[1]](private(sys.argv[2]))

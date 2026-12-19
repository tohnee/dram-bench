"""Supplement frozen after receipt but before scoring. No session counted as another event."""

import sys
import time
from collections import Counter
from itertools import combinations
from pathlib import Path

from v6.field import DAY
from v6.seal import private, valid
from v8.blind import exclusive
from v11.core import digest, encode, output, read, require, sha

from v18 import field, queue, trial

CUSTODY = Path("data/v18/custody.json")
RESULT = trial.R / "sensitivity.json"


def receipt(root):
    pin = trial.check()
    require(digest(root / "plan.json") == pin)
    out = {}
    for i, m in trial.ORDER:
        key = f"{i}-{m}"
        req = read(root / (key + ".request"))
        res = read(root / (key + ".response"))
        require(req["plan"] == pin and req["model"] == m and req["round"] == i)
        require(res["status"] == "ok" and valid(res["response_sha256"]))
        out[key] = {
            "raw": res["response_sha256"],
            "receipt": sha(encode([req, res])),
            "function": sha(res["text"].encode()),
        }
    return {
        "plan": pin,
        "records": out,
        "source": digest(Path("tools/v18/sensitivity.py")),
        "timing": "After fixed submissions, before joining or scoring. Secondary 5% checks. 32 common tie salts; paired seven-day hits summed within each event over 3 rounds; conditional flips by day or part, Holm within axis. No ranking.",
    }


def freeze(root):
    require(not field.STAMP.exists() and not field.RESULT.exists())
    seals = receipt(root)
    exclusive(CUSTODY, encode(seals | {"time_ns": time.time_ns()}))


def flip(deltas):
    """Two-sided sign randomization. Requires exchangeable, independent group signs."""
    obs = sum(deltas)
    hist = {0: 1}
    n = 0
    for d in deltas:
        require(type(d) is int)
        if not d:
            continue
        n += 1
        counts = Counter()
        for a, c in hist.items():
            counts[a + d] += c
            counts[a - d] += c
        hist = counts
    p = sum(c for a, c in hist.items() if abs(a) >= abs(obs)) / (2**n)
    return {
        "discordant_groups": n,
        "net_votes": obs,
        "p": p,
        "minimum_possible_p": min(1, 2 / (2**n)),
        "drop_one_net_range": [obs - max(deltas), obs - min(deltas)]
        if deltas
        else None,
    }


def correct(table):
    prev = 0
    for i, k in enumerate(sorted(table, key=lambda k: table[k]["p"])):
        r = table[k]
        prev = max(prev, min(1, r["p"] * (len(table) - i)))
        r["holm"] = prev


def contrast(rows, chosen):
    early = {
        i for i, r in enumerate(rows) if r["lead"] is not None and r["lead"] >= 7 * DAY
    }
    sets = {"count": [chosen["count"]] * 3}
    for name in trial.CONFIGS:
        keys = [f"{r}-{name}" for r in range(3)]
        if all(key in chosen for key in keys):
            sets[name] = [chosen[key] for key in keys]
    contrasts = {}
    for axis in ("t", "part"):
        block = {}
        for base, model in combinations(sets, 2):

            def support(arm, i):
                return sum(i in subset for subset in sets[arm])

            by = Counter()
            for i in early:
                by[rows[i][axis]] += support(model, i) - support(base, i)
            block[f"{model} minus {base}"] = flip(list(by.values()))
        correct(block)
        contrasts[axis] = block
    return contrasts


def compute(root):
    locked = read(CUSTODY)
    freeze_time = locked.pop("time_ns")
    require(receipt(root) == locked and freeze_time < read(field.STAMP)["locked_ns"])
    _, rows, _, votes = field.load(root)
    scores = queue.controls(rows)
    scores.update({k: [arr[r["i"]] for r in rows] for k, arr in votes.items()})
    entries = [(r["id"], r["t"]) for r in rows]
    early = {
        i for i, r in enumerate(rows) if r["lead"] is not None and r["lead"] >= 7 * DAY
    }
    chosen = {k: queue.schedule(entries, z) for k, z in scores.items()}
    salts = {}
    for k, z in scores.items():
        values = [
            len(queue.schedule(entries, z, 5, f"v18-tie-{r}") & early)
            for r in range(32)
        ]
        salts[k] = [min(values), max(values)]
    return {
        "custody": digest(CUSTODY),
        "stamp": digest(field.STAMP),
        "eligible_early": len(early),
        "contrasts": contrast(rows, chosen),
        "week_hits_tie_range": salts,
        "rankable": False,
    }


if __name__ == "__main__":
    op, directory = sys.argv[1:]
    root = private(directory)
    if op == "freeze":
        freeze(root)
    elif op == "score":
        output(compute(root))
    else:
        raise ValueError(op)

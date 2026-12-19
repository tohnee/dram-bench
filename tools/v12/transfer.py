"""Post hoc transfer of the three frozen swap functions. No new model calls."""

import argparse
import math
import random
from itertools import combinations, product
from pathlib import Path

from v6.seal import private
from v7.panel import holm
from v8 import blind
from v11.core import digest, encode, output, read, require, sha

from v12.events import MODELS, D, R, baseline, metric
from v12.panel import executable

N = 192
ARMS = ("crossed", "missing", "confounded", "renamed")
BASE = (0.015, 0.045)
POWER = (0.12, 0.26)
LOCK = D / "transfer.json"


def components(row):
    m, s, c, h, *_ = row
    return (m, 4 + s, 8 + c, 10 if h else -1)


def cohort(seed):
    """Within-world common random numbers. Balanced interventions, no label screening."""
    r = random.Random(seed)
    out = []
    for _ in range(N):
        y = sorted(r.sample(range(11), r.randrange(3)))
        p = r.choice(BASE)
        rates = {i: r.choice(POWER) for i in y}
        slots = r.sample(range(4), 4)
        ports = r.sample(range(2), 2)
        ids = (
            r.sample(range(4), 4)
            + r.sample(range(4, 8), 4)
            + r.sample([8, 9], 2)
            + [10]
        )
        full = []
        fixed = []
        for m, s, h in product(range(4), range(4), range(2)):
            n = r.randint(6, 14)
            u = [r.random() for j in range(n)]
            for rows, j, c in (
                (full, s, ports[(s + m) % 2]),
                (fixed, slots[m], ports[slots[m] % 2]),
            ):
                row = [m, j, c, h]
                error = 1 - (1 - p) * math.prod(
                    1 - rates.get(i, 0) for i in components(row)
                )
                rows.append([*row, sum(v < error for v in u), n])
        order = r.sample(range(32), 32)
        x = [full[i] for i in order]
        sparse = x[:10]
        renamed = [
            [ids[m], ids[s + 4] - 4, ids[c + 8] - 8, h, e, n]
            for m, s, c, h, e, n in reversed(sparse)
        ]
        rows = (x, sparse, [fixed[i] for i in order], renamed)
        out.append(
            [
                {"x": {"rows": v}, "y": sorted(ids[j] for j in y) if i == 3 else y}
                for i, v in enumerate(rows)
            ]
        )
    return out


def freeze():
    records = read(R / "panel.json")["models"]
    sources = {m: records[m]["swap"]["source"] for m in MODELS}
    seed = sha(encode(sources))
    worlds = cohort(seed)
    require(len({sha(encode(r["x"])) for w in worlds for r in w}) == N * 4)
    return {
        "worlds": N,
        "seed": seed,
        "cases": sha(encode(worlds)),
        "sources": sources,
        "scorer": digest(Path(__file__)),
        "arms": list(ARMS),
        "endpoint": "Exact set, per arm. Renamed is a paired robustness check. McNemar exact, Holm 3x3.",
        "post_hoc": True,
        "rankable": False,
        "extra_calls": 0,
    }


def evaluate(code, rows):
    # Fresh VM per input, 8 VMs per sandbox process. Split failed batches without taking best-of.
    def once(batch):
        res = blind.guest(code, [row["x"] for row in batch])
        if "outputs" in res:
            return res["outputs"]
        if len(batch) == 1:
            return [None]
        return [once([item])[0] for item in batch]

    preds = []
    for i in range(0, len(rows), 8):
        batch = rows[i : i + 8]
        for row, a, b in zip(batch, once(batch), once(batch), strict=True):
            preds.append(
                a
                if a == b
                and metric("swap", row["y"], a) is not None
                and metric("swap", row["y"], b) is not None
                else None
            )
    return preds


def run(calls):
    spec = read(LOCK)
    require(spec == freeze())
    cases = [r for w in cohort(spec["seed"]) for r in w]
    forecasts = {}
    for model, h in spec["sources"].items():
        answer = read(private(calls) / f"swap-{model}.response")["text"]
        require(sha(answer.encode()) == h)
        forecasts[model] = evaluate(executable(answer), cases)
    return forecasts


def binom_tail(w, l):
    n = w + l
    return min(1, 2 * sum(math.comb(n, i) for i in range(min(w, l) + 1)) / 2**n)


def analyze(predictions):
    spec = read(LOCK)
    require(spec == freeze() and set(predictions) == set(MODELS))
    cases = cohort(spec["seed"])
    same = []
    dist = {}
    pairs = []
    scores = {}
    for i, arm in enumerate(ARMS):
        rows = [w[i] for w in cases]
        vectors = {}
        for m in MODELS:
            values = predictions[m][i::4]
            require(len(values) == N)
            raw = [metric("swap", r["y"], z) for r, z in zip(rows, values)]
            require(all(z is None or a is not None for a, z in zip(raw, values)))
            vectors[m] = [int(a == 1) for a in raw]
        dist[arm] = {
            "n": N,
            "correct": {m: sum(v) for m, v in vectors.items()},
            "invalid": {m: predictions[m][i::4].count(None) for m in MODELS},
            "highest_rate": sum(r["y"] == baseline("swap", r["x"]) for r in rows),
            "disagree": sum(len(set(t)) > 1 for t in zip(*vectors.values())),
            "all_wrong": sum(max(t) == 0 for t in zip(*vectors.values())),
            "constant_or_aliased": sum(
                len(
                    {
                        tuple(c in components(t) for t in r["x"]["rows"])
                        for c in range(11)
                    }
                    - {tuple([b] * len(r["x"]["rows"])) for b in (False, True)}
                )
                < 11
                for r in rows
            ),
        }
        scores[arm] = vectors
        if i == 3:
            continue
        for a, b in combinations(MODELS, 2):
            xy = list(zip(vectors[a], vectors[b]))
            w, l = xy.count((1, 0)), xy.count((0, 1))
            pairs.append(
                {"arm": arm, "a": a, "b": b, "w": w, "l": l, "p": binom_tail(w, l)}
            )
    for row, q in zip(pairs, holm([r["p"] for r in pairs])):
        row["holm"] = q
    for m in MODELS:
        xy = list(zip(scores["missing"][m], scores["renamed"][m]))
        same.append(
            {
                "model": m,
                "correct_to_wrong": xy.count((1, 0)),
                "wrong_to_correct": xy.count((0, 1)),
            }
        )
    return {
        "arms": dist,
        "pairs": pairs,
        "renaming": same,
        "post_hoc": True,
        "rankable": False,
        "worlds": N,
        "fault_counts": [sum(len(w[0]["y"]) == i for w in cases) for i in range(3)],
        "plan": digest(LOCK),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--calls", type=Path)
    mode.add_argument("--candidate", type=Path)
    a = cli.parse_args()
    if a.freeze:
        output(freeze())
    elif a.calls:
        output(run(a.calls))
    elif a.candidate:
        require(freeze() == read(LOCK))
        cases = [r for w in cohort(read(LOCK)["seed"]) for r in w]
        v = evaluate(executable(a.candidate.read_text()), cases)
        output(
            {
                k: {
                    "n": N,
                    "invalid": v[i::4].count(None),
                    "correct": sum(r["y"] == p for r, p in zip(cases[i::4], v[i::4])),
                }
                for i, k in enumerate(ARMS)
            }
        )
    else:
        output(analyze(read(R / "transfer-predictions.json")))

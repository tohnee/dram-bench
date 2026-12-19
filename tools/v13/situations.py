"""Public generation law. A fresh private seed is required for a new run."""

import itertools
import os
import random
import secrets
import sys

from v6.seal import private
from v8.evidence import lock_files
from v11.core import encode, read, require, sha

# Rows represent retention, sense, lane, package, fixture and supply anomalies.
# Columns model hold, voltage, spatial, lane, thermal, continuity, reference, swap and load probes.
SIGNS = ("110010001", "011010001", "001101000", "000111001", "001001110", "010010101")


def route(r, index):
    # Equipment availability and symptom propagation vary by event.
    available = r.sample(range(9), r.randint(5, 9))
    causes = (
        [()]
        + r.sample([(i,) for i in range(6)], 4)
        + r.sample(list(itertools.combinations(range(6), 2)), r.randint(2, 5))
    )
    r.shuffle(causes)
    fixes = [sum(1 << j for j in v) for v in causes]
    # Sometimes one service package replaces the whole assembly.
    if index % 3 == 1:
        fixes = [64 if v & 12 else v for v in fixes]
    preds = [
        [int(any(SIGNS[q][j] == "1" for q in h)) for j in available] for h in causes
    ]
    weights = [r.randint(1, 9) for _ in causes]
    if index % 4 == 0:
        first, second = next(
            (i, j)
            for i, j in itertools.combinations(range(len(fixes)), 2)
            if fixes[i] != fixes[j]
        )
        preds[second] = preds[first][:]
    actual = r.choices(range(len(weights)), weights=weights)[0]
    after = [[t, 1, r.randint(20, 80), 0] for t in range(3)]
    if index % 3 == 0:
        after[r.randrange(3)][3] = r.randint(1, 4)
    if index % 3 == 1:
        after[r.randrange(3)][1] = 0
    after += [[r.randrange(3), 0, 24, 3], [r.randrange(3), 1, 12, 2]]
    r.shuffle(after)
    return {
        "initial": {
            "phase": 0,
            "predict": preds,
            "prior": weights,
            "fix": fixes,
            "cost": [r.randint(1, 5) for j in available],
            "left": r.randint(4, 9),
        },
        "actual": actual,
        "after": after,
        "group": ["residual", "incomplete", "clear"][index % 3],
    }


def experiment(r, family):
    # One probe is a bundle of native histories. Noise and faults are hypothetical.
    rows = [v for v in read("results/v13/timing.json")["rows"] if v["family"] == family]
    profile = r.choice(sorted({v["profile"] for v in rows}))
    rows = [v for v in rows if v["profile"] == profile]
    modes = sorted(
        {
            (v["field"], v["setting"], i)
            for v in rows
            for i in (0, 1)
            if v["mutant"][i] != v["adjusted"]
        }
    )
    faults = r.sample(modes, r.randint(4, 6))
    tests = [
        r.sample(range(len(rows)), r.randint(2, 6)) for _ in range(r.randint(6, 8))
    ]
    for j, (field, setting, d) in enumerate(faults):
        k = r.choice(
            [
                a
                for a, v in enumerate(rows)
                if (v["field"], v["setting"]) == (field, setting)
                and v["mutant"][d] != v["adjusted"]
            ]
        )
        if k not in tests[j]:
            tests[j].append(k)
    fp = [r.randint(1, 12) for _ in tests]
    sens = [r.randint(78, 99) for _ in tests]
    p = [fp]
    for field, setting, d in faults:
        p.append(
            [
                sens[j]
                if any(
                    (rows[i]["field"], rows[i]["setting"]) == (field, setting)
                    and rows[i]["mutant"][d] != rows[i]["adjusted"]
                    for i in t
                )
                else fp[j]
                for j, t in enumerate(tests)
            ]
        )
    return {
        "initial": {
            "p": p,
            "weights": [r.randint(1, 10) for _ in p],
            "cost": [r.randint(1, 5) for j in tests],
            "budget": r.randint(5, 11),
        },
        "profile": profile,
        "group": family,
        "bundles": tests,
        "faults": faults,
    }


def make(seed, n):
    r = random.Random(seed)
    result = {
        "route": [route(r, i) for i in range(4 * n)],
        "design": [
            experiment(r, f) for f in ("DDR5", "HBM3", "HBM4") for _ in range(n)
        ],
    }
    for v in result.values():
        r.shuffle(v)
    return result


if __name__ == "__main__":
    os.umask(0o077)
    root = private(sys.argv[1])
    ids = set()
    for key, n in [("cases", 12), ("reserve", 3)]:
        seed = secrets.token_hex(32)
        rows = make(seed, n)
        for rr in rows.values():
            for row in rr:
                tag = sha(encode(row["initial"]))
                require(tag not in ids)
                ids.add(tag)
        lock_files(
            {"bundle.json": encode(rows), "seed": seed.encode()},
            root / (key + ".bin"),
            root / (key + ".key"),
        )
    print("Distinct synthetic inputs", len(ids))

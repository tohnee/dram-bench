"""Explicit finite models. Bit zero denotes resource zero. No foundry defaults."""

from collections import Counter
from itertools import combinations, product


def masks(n, k):
    for count in range(k + 1):
        for bits in combinations(range(n), count):
            yield sum(1 << b for b in bits)


def repair(x):
    # Each corner independently tolerates one distinct bad cell per ECC word.
    nr, nc = x["rows"], x["cols"]
    rs, cs = x["spares"]
    seen = set(map(tuple, x["faults"]))
    candidates = []
    for r, c in product(masks(nr, rs), masks(nc, cs)):
        fuse = r | (c << nr)
        if any(fuse >> j & 1 for j in x["blocked"]):
            continue
        words = Counter(
            (corner, x["links"][i][j])
            for i, j, corner in seen
            if not (r >> i & 1 or c >> j & 1)
        )
        if max(words.values(), default=0) <= 1:
            candidates.append((fuse.bit_count(), sum(words.values()), r, c))
    if not candidates:
        return [False, -1, -1, -1, -1]
    n, res, r, c = min(candidates)
    return [n <= x["budget"], n, r, c, res]


def screen(x):
    # Latest reading per die. A missing calibration cannot be turned into a negative.
    refs = dict(x["ref"])
    last = {d: (s, y) for d, s, y in x["sites"]}
    counts = [0, 0, 0]
    for site, y in last.values():
        k = 2 if site not in refs else int(not x["lo"] <= y - refs[site] <= x["hi"])
        counts[k] += 1
    return [counts[0] >= x["needed"], *counts]


def eco(x):
    candidates = []
    for mask in range(1 << len(x["cells"])):
        if any((mask >> i & 1) and (mask >> j & 1) for i, j in x["conflicts"]):
            continue
        use = [i for i in range(len(x["cells"])) if mask >> i & 1]
        margin = min(
            min(
                h + sum(x["cells"][i][p][0] for i in use),
                s - sum(x["cells"][i][p][1] for i in use),
            )
            for p, (h, s) in enumerate(x["paths"])
        )
        if margin >= 0:
            candidates.append((sum(x["area"][i] for i in use), -margin, mask))
    if not candidates:
        return [False, -1, -1, -1]
    area, neg, mask = min(candidates)
    return [area <= x["budget"], area, mask, -neg]


def generate(rng, held):
    """Development restricts to one corner, complete calibration and disjoint ECOs."""
    I = rng.randint
    for j in range(10):
        while True:
            n = 6 if held else 4
            x = {
                "kind": "repair",
                "rows": n,
                "cols": n,
                "spares": [2, 2],
                "links": [[(i ^ k) % 3 for k in range(n)] for i in range(n)],
                "blocked": [rng.randrange(2 * n)] if held else [],
                "faults": [
                    [
                        rng.randrange(n),
                        rng.randrange(n),
                        rng.randrange(2) if held else 0,
                    ]
                    for _ in range(10 if held else 5)
                ],
                "budget": 0,
            }
            x["faults"] += x["faults"][:2]
            optimum = repair(x)[1]
            if optimum > 0:
                break
        if held and j % 4 == 0:
            yield (
                "multicorner",
                [
                    {**x, "budget": optimum},
                    {**x, "budget": optimum, "blocked": list(range(n * 2))},
                ],
            )
        else:
            yield (
                "multicorner" if held else "singlecorner",
                [{**x, "budget": optimum - d} for d in (0, 1)],
            )
        while True:
            x = {
                "kind": "screen",
                "lo": 88,
                "hi": 109,
                "ref": [[s, I(-5, 5)] for s in range(3)],
                "sites": [[d, d % 3, I(81, 119)] for d in range(12)],
                "needed": 0,
            }
            if held:
                x["sites"] += [[d, (d + 1) % 4, I(83, 118)] for d in range(8)]
            ok = screen(x)[1]
            if 0 < ok < 12:
                break
        yield (
            "retest" if held else "firstpass",
            [{**x, "needed": ok + d} for d in (0, 1)],
        )
        while True:
            m = 8 if held else 4
            x = {
                "kind": "eco",
                "paths": [[I(-5, 1), I(4, 12)] for p in range(4)],
                "cells": [
                    [[I(0, 4), I(0, 4)] if held or p == i else [0, 0] for p in range(4)]
                    for i in range(m)
                ],
                "area": [I(1, 5) for i in range(m)],
                "conflicts": [[0, 1], [2, 4], [4, 7]] if held else [],
                "budget": 0,
            }
            optimum = eco(x)[1]
            if optimum > 0:
                break
        if held and j % 4 == 0:
            yield (
                "shared",
                [
                    {**x, "budget": optimum},
                    {**x, "budget": optimum, "paths": [[-50, 1], *x["paths"][1:]]},
                ],
            )
        else:
            yield (
                "shared" if held else "dedicated",
                [{**x, "budget": optimum - d} for d in (0, 1)],
            )

"""Rebuild the public portion and seal new hardware simulations outside Git."""

import functools
import json
import math
import operator
import os
import secrets
import sys
from pathlib import Path

from v6.seal import private
from v8 import blind, evidence
from v11.core import digest, encode, read, require, sha
from v13.mixed import prepare

from v15 import field, rig

D = Path("data/v15")
R = Path("results/v15")
DEMO, TEST, RESERVE = 24, 80, 24


def draw(q, k):
    if k == 0:
        a = q.randint(2, 21)
        return [
            0,
            a,
            a + q.randint(6, 24),
            a + q.randint(3, 22) if q.random() < 0.9 else 160,
            q.randint(12, 55),
            q.randrange(2),
        ]
    if k == 1:
        # Random, physically admissible events; no overflow under a simultaneous pop and push.
        mask = pop = ue = n = 0
        for t in range(20):
            take = n > 0 and (q.random() < 0.1 if n < 8 else q.random() < 0.5)
            if take:
                pop |= 1 << t
                n -= 1
            if n < 8 and q.random() < 0.73:
                mask |= 1 << t
                n += 1
                if q.random() < 0.28:
                    ue |= 1 << t
        return [1, mask ^ ue, ue, pop, 0, 0]
    f = q.randint(2, 1022)
    while math.gcd(f, 1023) != 1:
        f = q.randint(2, 1022)
    return [
        2,
        q.choice([765, 766, 767, 767, 767, 768, 769]),
        q.randrange(2),
        q.randrange(1023),
        f,
        0,
    ]


def seal(root):
    q = secrets.SystemRandom()
    seen = set(map(tuple, rig.public()))
    samples = []
    for k in range(3):
        for _ in range(DEMO + TEST + RESERVE):
            p = draw(q, k)
            while tuple(p) in seen:
                p = draw(q, k)
            samples.append(p)
            seen.add(tuple(p))
    val = rig.measure(samples)
    require(val == rig.measure(samples, True))
    groups = [[r for r in val if r["pins"][0] == k] for k in range(3)]
    spec = {}
    for key, items in [
        ("live", [g[:-RESERVE] for g in groups]),
        ("reserve", [g[-RESERVE:] for g in groups]),
    ]:
        spec[key] = evidence.lock_files(
            {"rows.json": encode(items)}, root / (key + ".bin"), root / (key + ".key")
        )
    spec.update(
        bench=digest(rig.BENCH),
        driver=digest(Path(rig.__file__)),
        generator=digest(Path(__file__)),
    )
    blind.exclusive(root / "seal.json", encode(spec))


def live(root, recheck=False):
    spec = read(root / "seal.json")
    groups = json.loads(
        evidence.unpack(root / "live.bin", root / "live.key", spec["live"])["rows.json"]
    )
    require(len(groups) == 3)
    rows = []
    if recheck:
        val = functools.reduce(operator.iadd, groups, [])
        for native in (False, True):
            require(rig.measure([r["pins"] for r in val], native) == val)
    for k, g in enumerate(groups):
        require(len(g) == DEMO + TEST and all(v["pins"][0] == k for v in g))
        train = [[v["pins"][1:], v["fail"]] for v in g[:DEMO]]
        for v in g[DEMO:]:
            name = rig.GROUPS[k]
            rows.append(
                {
                    "x": {"kind": name, "train": train, "query": v["pins"][1:]},
                    "group": name,
                    "y": [v["fail"]],
                }
            )
    return rows


def maps():
    _audit, x, t, q, labels = prepare()
    # Remove ALSO identical pooled inputs. Training on examples of pure patterns only.
    seen = set()
    bins = {i: [] for i in (0, 1, 2, 4, 8, 16, 32, 64, 128)}
    for img, label in zip(x, t, strict=True):
        v = img.astype(int).tolist()
        if tuple(v) in seen:
            continue
        seen.add(tuple(v))
        if len(bins[label]) < 5:
            bins[label].append(v)
    train = [[v, int(k)] for k in bins for v in bins[k]]
    rows = []
    masks = [(1, "center"), (4, "edge_loc"), (64, "scratch")]
    # One different wafer per query. Hash order independent of the target labels.
    for img, label in zip(q, labels, strict=True):
        v = img.astype(int).tolist()
        if tuple(v) in seen:
            continue
        seen.add(tuple(v))
        bit, tag = masks[len(rows) % 3]
        rows.append(
            {
                "x": {"train": train, "query": v, "target": bit},
                "y": [int(bool(label & bit))],
                "group": tag,
            }
        )
        if len(rows) == 288:
            break
    require(len(rows) == 288 and len(train) == 45)
    return rows


def public():
    return {"ticket": field.cohort(read(field.CACHE))[0], "maps": maps()}


def commit(rows):
    return {k: {"sha256": sha(encode(v)), "n": len(v)} for k, v in rows.items()}


if __name__ == "__main__":
    os.umask(0o077)
    op, target = sys.argv[1:]
    root = private(target)
    if op == "seal":
        seal(root)
    elif op == "check":
        live(root, True)
    else:
        raise ValueError(op)

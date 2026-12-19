"""Private mechanism calibration. Only the validation packet is eligible for this protocol."""

import json, math
from statistics import mean
from v10.core import D, require, read, unique, strict_pairs, sha, encode
from v8.evidence import unpack


def inspect(rows, n=6):
    seen = set()
    for row in rows:
        x, y, mask, mute = [row[k] for k in ("x", "y", "mask", "mute")]
        require(type(row["product"]) == int and row["product"] in range(7))
        require(
            len(x) == len(mute) == 20
            and len(mask) == len(set(mask)) == 6
            and set(mask) <= set(range(20))
        )
        require(all(type(i) == int and 0 <= i <= 96 for i in x))
        require(
            all(
                len(a) == n and all(type(v) == int and 0 <= v <= f for v in a)
                for a, f in zip(mute, x)
            )
        )
        # Ablating precisely the active causes must lower at least one count.
        require(
            y == [k for k in range(n) if any(a[k] < f for a, f in zip(mute, x))]
            and len(y) <= 2
        )
        key = sha(encode(x))
        require(key not in seen)
        seen.add(key)


def centroid(x):
    by = {}
    for obs, y in x["train"]:
        by.setdefault(tuple(y), []).append(obs)
    centers = {k: list(map(mean, zip(*v))) for k, v in by.items()}
    out = []
    # Compare observed coordinates with singletons and the independent union of two deviations.
    vectors = centers.copy()
    base = centers[()]
    for a in range(6):
        for b in range(a):
            vectors[b, a] = [
                96 - (96 - i) * (96 - j) / max(1, 96 - k)
                for i, j, k in zip(centers[a,], centers[b,], base)
            ]
    for q in x["query"]:
        d = {
            k: sum((i - j) ** 2 for i, j in zip(v, q) if j is not None)
            for k, v in vectors.items()
        }
        out.append(list(min(d, key=d.get)))
    return out


def prepare(root):
    meta = read(D / "packets.json")["validation"]
    rows = json.loads(
        unpack(root / "validation.bin", root / "validation.key", meta["sha256"])[
            "rows.json"
        ],
        object_pairs_hook=unique,
    )
    inspect(rows)
    train = [[r["x"], r["y"]] for r in rows if r["product"] < 3]
    require(len(train) == meta["training"] and all(len(y) < 2 for x, y in train))
    inputs = []
    targets = []
    for view in ("full", "partial"):
        for prod in range(3, 7):
            subset = [r for r in rows if r["product"] == prod]
            require(len(subset) == 33)
            q = [
                [
                    None if view == "partial" and i in r["mask"] else v
                    for i, v in enumerate(r["x"])
                ]
                for r in subset
            ]
            inputs.append(dict(train=train, query=q))
            targets.append([r["y"] for r in subset])
    return (
        inputs,
        targets,
        {
            "clear": [[[] for _ in group] for group in targets],
            "centroid_union": [centroid(x) for x in inputs],
        },
    )


def assess(y, p):
    for a, b in strict_pairs(y, p):
        require(
            isinstance(b, list)
            and len(b) <= 2
            and all(type(k) == int and 0 <= k < 6 for k in b)
            and b == sorted(set(b))
        )
    cells = []
    for k in range(6):
        cells.append(
            sum(k in a and k in b for a, b in zip(y, p)) / sum(k in a for a in y)
        )
    return dict(
        n=len(y),
        hits=sum(a == b for a, b in zip(y, p)),
        exact=mean(a == b for a, b in zip(y, p)),
        macro_recall=mean(cells),
        false_clear=sum(bool(a) and not b for a, b in zip(y, p)),
        false_hold=sum(not a and bool(b) for a, b in zip(y, p)),
        by_cardinality=[
            dict(
                n=sum(len(a) == i for a in y),
                hits=sum(a == b and len(a) == i for a, b in zip(y, p)),
            )
            for i in range(3)
        ],
    )


def score(y, p):
    require(len(y) == 8 and y[:4] == y[4:])
    scores = [assess(a, b) for a, b in strict_pairs(y, p)]
    truth = sum(y[:4], [])
    ret = {}
    for label, o in [("full", 0), ("partial", 4)]:
        ret[label] = dict(
            **assess(truth, sum(p[o : o + 4], [])), products=scores[o : o + 4]
        )
    flips = [(a == b, a == c) for a, b, c in zip(truth, sum(p[:4], []), sum(p[4:], []))]
    ret["lost"] = flips.count((True, False))
    ret["gained"] = flips.count((False, True))
    return ret

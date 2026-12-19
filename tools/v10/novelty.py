"""Known vs unseen mechanisms on the calibration packet. Never reads the reserved packet."""

import itertools
import math
import sys
from pathlib import Path
from statistics import mean

from v9.fab import risk

from v10 import isolate
from v10.core import bounded, output, require, strict_pairs


def distance(q, v):
    return math.sqrt(
        mean((i - j) ** 2 for i, j in zip(q, v, strict=True) if i is not None)
    )


def novelty(train, query):
    # Fit an upper 95% order statistic to leave-one-out distances among training singletons + healthy.
    # No threshold search over held-out cases. Composite faults are a specificity stressor.
    require(len(train) > 1)
    radius = sorted(
        min(distance(q, x) for j, x in enumerate(train) if j != i)
        for i, q in enumerate(train)
    )[math.ceil(0.95 * len(train)) - 1]
    return [min(distance(q, x) for x in train) / max(1e-12, radius) for q in query]


def binary(y, p):
    for a, b in strict_pairs(y, p):
        require(type(a) == int and a in (0, 1) and bounded(b, 0, 1e9))
    require(0 < sum(y) < len(y))
    tp = sum(a and b > 1 for a, b in zip(y, p))
    fp = sum(not a and b > 1 for a, b in zip(y, p))
    return dict(
        n=len(y),
        unknown=sum(y),
        detected=tp,
        known_alerts=fp,
        balanced_accuracy=0.5 * (tp / sum(y) + 1 - fp / (len(y) - sum(y))),
        ap=risk(y, p)["ap"],
    )


def replay(root):
    xs, targets, _ = isolate.prepare(root)
    out = {}
    for name, o in [("full", 0), ("partial", 4)]:
        query = sum([b["query"] for b in xs[o : o + 4]], [])
        truth = sum(targets[o : o + 4], [])
        folds = []
        for hidden in itertools.combinations(range(6), 2):
            train = [v for v, y in xs[0]["train"] if set(y).isdisjoint(hidden)]
            require(len(train) == 66)
            y = [int(not set(g).isdisjoint(hidden)) for g in truth]
            p = novelty(train, query)
            folds.append(binary(y, p))
        out[name] = dict(
            train=len(train),
            test=len(query),
            unknown=sum(y),
            folds=len(folds),
            balanced_accuracy=mean(f["balanced_accuracy"] for f in folds),
            ap=mean(f["ap"] for f in folds),
            range_ba=[
                min(f["balanced_accuracy"] for f in folds),
                max(f["balanced_accuracy"] for f in folds),
            ],
        )
    return dict(
        reused_targets=132,
        method="leave two mechanisms and four product groups out, fit only on development",
        rankable=False,
        **out,
    )


if __name__ == "__main__":
    output(replay(Path(sys.argv[1])))

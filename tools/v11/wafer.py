"""WM-811K. Leave entire lots out, quantify duplicate selection effects and rare-class errors."""

from statistics import mean
import math
from collections import Counter
from v9.fab import risk
from v11.core import require, sha, encode, output, strict_pairs
from v11.wafer_source import OUT, N

CLASSES = [
    "none",
    "Loc",
    "Edge-Loc",
    "Center",
    "Edge-Ring",
    "Scratch",
    "Random",
    "Donut",
    "Near-full",
]


def held(lot):
    return int(sha(("wm11/" + str(lot)).encode()), 16) % 5 == 0


def dataset():
    import pandas as pd

    a = pd.read_csv(OUT, keep_default_na=False)
    require(
        len(a) == N
        and (a.valid == a.nominal).all()
        and (a.valid > 0).all()
        and a.failed.between(0, a.valid).all()
    )
    require(
        not a.duplicated(["lot", "index"]).any() and a["index"].between(1, 25).all()
    )
    require(set(a.label) == set(CLASSES + ["unlabeled"]))
    a["test"] = a.lot.map({k: held(k) for k in a.lot.unique()})
    a["unique_map"] = ~a.duplicated("fingerprint", keep=False)
    return a


def forecast(a):
    # At least five seen maps and five unobserved maps per scored lot.
    def grouped(rows):
        return rows.groupby("lot").agg(
            bad=("failed", "sum"), n=("valid", "sum"), count=("index", "size")
        )

    dev = a[~a.test]
    first = grouped(a[a.test & (a["index"] <= 5)])
    rest = grouped(a[a.test & (a["index"] > 5)])
    ids = first.index[first["count"] == 5].intersection(rest.index[rest["count"] >= 5])
    y = (rest.bad / rest.n).loc[ids].tolist()
    p = (first.bad / first.n).loc[ids].tolist()
    rate = float(dev.failed.sum() / dev.valid.sum())

    def metric(v):
        errs = [abs(w - t) for w, t in strict_pairs(y, v)]
        return dict(
            mae=mean(errs),
            p95_abs=sorted(errs)[math.ceil(0.95 * len(y)) - 1],
            high_fail=risk([int(t > 0.1) for t in y], v),
        )

    return dict(
        lots=len(ids),
        targets=int(rest["count"].loc[ids].sum()),
        digest=sha(encode([ids.tolist(), y, p])),
        dev_constant=metric([rate] * len(y)),
        first_five=metric(p),
        mean_fail=mean(y),
    )


def prepare():
    import numpy as np

    a = dataset()
    u = a[a.unique_map]
    audit = dict(
        maps=len(a),
        lots=int(a.lot.nunique()),
        test_lots=int(a[a.test].lot.nunique()),
        repeated_after_first=int(a.fingerprint.duplicated().sum()),
        unique_only=len(u),
        shared_raw=len(set(a[a.test].fingerprint) & set(a[~a.test].fingerprint)),
        labels=dict(Counter(a.label)),
        position_holdout_raw=forecast(a),
        position_holdout_unique=forecast(u),
    )
    # No label imputation. Keep at most one labeled map per lot in each split.
    b = (
        u[u.label != "unlabeled"]
        .sort_values(["lot", "index"])
        .drop_duplicates("lot")
        .copy()
    )
    b["rate"] = b.failed / b.valid
    keys = "rate r0 r1 r2 r3 cx cy eccentricity adjacent".split()

    def features(rows):
        return rows[keys].astype(float).round(6).values.tolist()

    train = []
    for i, name in enumerate(CLASSES):
        pool = b[(~b.test) & (b.label == name)].sort_values("fingerprint").head(24)
        require(len(pool) > 0)
        train += [[row, i] for row in features(pool)]
    test = b[b.test].sort_values("fingerprint")
    require(set(test.label) == set(CLASSES))
    query = features(test)
    truth = [CLASSES.index(q) for q in test.label]
    audit.update(
        dev_examples=dict(Counter(CLASSES[y] for _, y in train)),
        labeled_test_lots=len(truth),
    )
    x = []
    y = []
    knn = []
    tr = np.array([f for f, _ in train])
    sd = np.maximum(0.01, tr.std(axis=0))
    for j in range(0, len(query), 32):
        q = query[j : j + 32]
        x.append(dict(train=train, query=q))
        y.append(truth[j : j + 32])
        match = ((((np.array(q)[:, None, :] - tr) / sd) ** 2).sum(axis=2)).argmin(
            axis=1
        )
        knn.append([train[z][1] for z in match])
    return x, y, dict(always_none=[[0] * len(z) for z in y], nearest=knn), audit


def score(y, p):
    cm = [[0] * len(CLASSES) for _ in CLASSES]
    for targets, pred in strict_pairs(y, p):
        for t, v in strict_pairs(targets, pred):
            require(type(v) == int and 0 <= v < len(CLASSES))
            cm[t][v] += 1
    n = sum(map(sum, cm))
    per = {}
    for i, k in enumerate(CLASSES):
        total = sum(cm[i])
        hit = cm[i][i]
        require(total > 0)
        per[k] = dict(
            n=total, recall=hit / total, f1=2 * hit / (total + sum(r[i] for r in cm))
        )
    return dict(
        n=n,
        accuracy=sum(cm[i][i] for i in range(len(cm))) / n,
        balanced_accuracy=mean(z["recall"] for z in per.values()),
        macro_f1=mean(z["f1"] for z in per.values()),
        per_class=per,
        confusion_true_rows=cm,
        order=CLASSES,
    )


def replay():
    x, y, c, a = prepare()
    return dict(audit=a, controls={k: score(y, v) for k, v in c.items()})


if __name__ == "__main__":
    output(replay())

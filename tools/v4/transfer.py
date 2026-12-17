"""Exploratory leave-one-vendor-out transfer. No private data or production claim."""

import math, statistics, random
from pathlib import Path
from collections import defaultdict
from . import latency
from .panel import read, save, check, digest

DATA = Path("data/v4/transfer.json")
PATS = ["0x0", "0xaa", "0xcc", "0xff"]
TEXT = """Predict unseen pattern stress responses on DRAM DIMMs from a held-out supplier. This is a blinded empirical extrapolation, no external resources. Temperature 20 C, tRCD 7.5 ns, tRP 12.5 ns, tRAS 35 ns. Each value is log10(1 + 10^9 * median observed DIMM bit error ratio for that pattern across runs). A zero is an observed zero, not a reliability guarantee. Input features x are in pattern order 0x00,0xaa,0xcc. Target y is pattern 0xff in the SAME transformed units. Training data are from two other suppliers. group labels denote training supplier only. Predict all query targets (one new supplier). Primary loss is mean absolute error of point estimates. Secondary loss is central 80% interval score (hi-lo)+10*max(lo-y,0,y-hi). Smaller is better. Submit exactly one JSON object mapping every query ID to [point,lo,hi] with 0<=lo<=point<=hi<=9.000001. Intervals should reflect cross-supplier uncertainty. No explanations."""


def extract():
    d = defaultdict(list)
    vendors = {}
    for r in latency.acquire():
        if (r["Temperature"], r["tRCD"], r["tRP"], r["tRAS"]) != (
            "20",
            "7.5",
            "12.5",
            "35.0",
        ):
            continue
        d[r["Label"], r["Pattern"]].append(float(r["DIMMBER"]))
        check(
            vendors.setdefault(r["Label"], r["VendorMask"]) == r["VendorMask"],
            "conflicting vendor",
        )

    def cv(x):
        return round(math.log10(1 + 1e9 * statistics.median(x)), 6)

    return dict(
        sha256=latency.SHA,
        patterns=PATS,
        rows=[
            dict(
                label=l,
                vendor=v,
                z=[cv(d[l, p]) for p in PATS],
                n=[len(d[l, p]) for p in PATS],
            )
            for l, v in sorted(vendors.items())
        ],
    )


def folds():
    d = read(DATA)["rows"]
    check(len({x["label"] for x in d}) == len(d) == 30, "unexpected modules")
    check({x["vendor"] for x in d} == set("ABC"), "wrong holdout groups")
    for i, v in enumerate("ABC"):
        rng = random.Random(44771 + i)
        train = []
        target = {}
        query = []
        seen = {}
        for row in d:
            x = row["z"][:3]
            y = row["z"][3]
            if row["vendor"] == v:
                k = f"{rng.getrandbits(64):016x}"
                target[k] = y
                query.append(dict(id=k, x=x))
            else:
                g = seen.setdefault(row["vendor"], len(seen))
                train.append(dict(group=g, x=x, y=y))
        rng.shuffle(train)
        rng.shuffle(query)
        yield v, dict(prompt=TEXT, train=train, query=query), target


def export(root):
    p = Path(root)
    p.mkdir(exist_ok=False, parents=True)
    for group, packet, _ in folds():
        save(p / group / "tasks.json", packet)
    return manifest()


def manifest():
    return {v: digest(q) for v, q, t in folds()}


def evaluate(root, archive=False):
    details = []
    all_scores = defaultdict(list)
    for v, p, t in folds():
        if not archive:
            check(
                digest(read(Path(root) / v / "tasks.json")) == digest(p), "changed fold"
            )
        a = read(Path(root) / (v + ".json" if archive else v + "/answers.json"))
        check(type(a) == dict and set(t) == set(a), "incomplete or wrong holdout")
        tr = p["train"]
        median = statistics.median
        mean = statistics.fmean
        points = []
        scores = defaultdict(list)
        for row in p["query"]:
            k = row["id"]
            x = row["x"]
            y = t[k]
            r = a[k]
            check(
                type(r) == list
                and len(r) == 3
                and all(type(b) in (float, int) for b in r)
                and 0 <= r[1] <= r[0] <= r[2] <= 9.000001,
                "malformed forecast",
            )
            z, lo, hi = r
            nearest = sorted(
                tr, key=lambda o: sum(abs(b - c) for b, c in zip(o["x"], x))
            )[:3]
            pred = dict(
                subject=z,
                copy_cc=x[2],
                training_median=median(o["y"] for o in tr),
                knn3=median(o["y"] for o in nearest),
            )
            for name, yp in pred.items():
                scores["mae_" + name].append(abs(yp - y))
            scores["interval_score"].append((hi - lo) + 10 * max(lo - y, 0, y - hi))
            scores["coverage"].append(float(lo <= y <= hi))
            scores["width"].append(hi - lo)
            points.append(dict(id=k, target=y, predictions=pred, lo=lo, hi=hi))
        metrics = {key: mean(vals) for key, vals in scores.items()}
        for key, value in metrics.items():
            all_scores[key].append(value)
        details.append(
            dict(held_out_vendor=v, n=len(t), metrics=metrics, points=points)
        )
    return dict(
        protocol="public-transfer-0.4",
        exploratory=True,
        production_authorized=False,
        packets=manifest(),
        macro={k: mean(vals) for k, vals in all_scores.items()},
        module_weighted={
            k: sum(f["n"] * f["metrics"][k] for f in details)
            / sum(f["n"] for f in details)
            for k in all_scores
        },
        closer_than_copy=sum(
            abs(r["predictions"]["subject"] - r["target"])
            < abs(r["predictions"]["copy_cc"] - r["target"])
            for f in details
            for r in f["points"]
        ),
        folds=details,
    )

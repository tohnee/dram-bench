"""WM-811K retrospective lot-tail challenge, separate from the gated VQA source."""

import argparse
import math
from bisect import bisect_right
from collections import Counter
from pathlib import Path

from v11 import wafer, wafer_source
from v11.core import digest, encode, output, read, require, sha
from v16.plant_metrics import audit_queue, disjoint, queue

from v17 import wafer_review as review

PLAN = Path("data/v17/wafer-plan.json")
PIN = "00cfc7ad963ec4d3623625192b2bb4a5eaa35b9beed2d090da82b58964e6e953"
RESULT = Path("results/v17/wafer.json")


def partition(lot, salt):
    return int(sha((salt + str(lot)).encode()), 16) % 10


def panel():
    import gzip
    import hashlib

    require(digest(wafer_source.V / "wm.zip") == wafer_source.LOCK)
    with gzip.open(wafer_source.OUT, "rb") as handle:
        require(
            hashlib.file_digest(handle, "sha256").hexdigest()
            == read("data/v16/plant-sources.json")["derived_sha256"]["X29"]
        )
    a = wafer.dataset()
    meta = a.groupby("lot").agg(
        unique=("unique_map", "min"),
        prior_test=("test", "max"),
        n=("index", "size"),
        start=("index", "min"),
        stop=("index", "max"),
    )
    dev = meta[~meta.prior_test]
    dedup = dev[dev.unique]
    chosen = dedup.index[(dedup.n >= 15) & (dedup.start == 1) & (dedup.n == dedup.stop)]
    frame = a[a.lot.isin(chosen)].sort_values(["lot", "index"])
    require(not frame.fingerprint.duplicated().any() and not frame.test.any())
    # No intermediate measurements, image class or lot IDs are exposed to the scoring rules.
    kept = {}
    for lot, z in frame.groupby("lot", sort=True):
        pairs = list(zip(z.failed, z.valid, strict=True))
        x = visible(pairs[:5])
        if x[0] <= 0.10:
            kept[int(lot)] = (x, fraction(pairs[-5:]))
    return kept, {
        "all": len(meta),
        "historical_test_excluded": len(meta) - len(dev),
        "duplicate_lot_excluded": len(dev) - len(dedup),
        "incomplete_or_short": len(dedup) - len(chosen),
        "already_high": len(chosen) - len(kept),
        "eligible": len(kept),
        "retained_fingerprint_overlap": 0,
    }


def fraction(rows):
    require(rows and all(0 <= a <= b and b > 0 for a, b in rows))
    return sum(a for a, b in rows) / sum(b for a, b in rows)


def visible(rows):
    require(len(rows) == 5)
    level = fraction(rows)
    rates = [a / b for a, b in rows]
    return (level, max(rates) - min(rates), fraction(rows[-2:]) - fraction(rows[:2]))


def quantile(v, pct):
    require(v and 0 < pct <= 100)
    return sorted(v)[math.ceil(len(v) * pct / 100) - 1]


def fit(train):
    """No training or threshold selection on evaluation features."""
    q99 = quantile([y - x[0] for x, y in train], 99)
    bins = [
        [quantile(list(col), j) for j in (20, 40, 60, 80)]
        for col in zip(*(x for x, y in train), strict=True)
    ]

    def group(x):
        return tuple(bisect_right(z, t) for z, t in zip(bins, x, strict=True))

    count = Counter(group(x) for x, y in train)
    bad = Counter(group(x) for x, y in train if y - x[0] > q99)
    base = sum(bad.values()) / len(train)
    require(0 < base < 1)

    def predict(x):
        g = group(x)
        return {
            "constant": base,
            "level": x[0],
            "spread": x[1],
            "trend": (x[2] + 1) / 2,
            "tail_frequency": (bad[g] + 2 * base) / (count[g] + 2),
        }

    dev = [predict(x) for x, y in train]
    thresholds = {k: quantile([z[k] for z in dev], 95) for k in dev[0]}
    return q99, base, thresholds, predict


def ratio(a, b):
    return a / b if b else None


def decision(rows, limit):
    released = [y for y, p, i in rows if p <= limit]
    total = sum(y for y, p, i in rows)
    n = len(rows)
    r = len(released)
    e = sum(released)
    return {
        "n": n,
        "positive": total,
        "released": r,
        "escape": e,
        "held_good": n - r - total + e,
        "miss": ratio(e, total),
        "risk_released": ratio(e, r),
        "coverage": ratio(r, n),
    }


def run(data):
    require(digest(PLAN) == PIN)
    plan = read(PLAN)
    ids = {k: partition(k, plan["salt"]) for k in data}
    development = sorted(k for k in ids if ids[k] < 5)
    test = sorted(k for k in ids if ids[k] >= 5)
    disjoint(development, test)
    q99, base, thresholds, predict = fit([data[i] for i in development])
    require(list(thresholds) == plan["rules"] and q99 > 0)
    # All probabilities and threshold decisions are determined before reading held outcomes.
    scores = [predict(data[i][0]) for i in test]
    truth = [int(data[i][1] - data[i][0][0] > q99) for i in test]
    methods = {}
    for key, cut in thresholds.items():
        rows = [(y, p[key], idx) for y, p, idx in zip(truth, scores, test, strict=True)]
        blocks = [[r for r in rows if ids[r[2]] == f] for f in range(5, 10)]
        require(all(blocks))
        methods[key] = {
            "threshold": cut,
            "pooled": queue(rows, sensitivity=False),
            "development_cut": decision(rows, cut),
            "test_blocks": [decision(b, cut) for b in blocks],
            "drop_block_ap": [
                queue([r for r in rows if ids[r[2]] != f], sensitivity=False)["ap"]
                for f in range(5, 10)
            ],
        }
    return {
        "dev_n": len(development),
        "dev_rate": base,
        "tail_delta": q99,
        "split_digest": sha(encode([development, test])),
        "scores_digest": sha(encode(scores)),
        "test_n": len(test),
        "test_positive": sum(truth),
        "methods": methods,
    }


def replay():
    data, info = panel()
    return {
        "scope": "adjacent_manufacturing",
        "rankable": False,
        "enterprise": "pending",
        "model_calls": 0,
        "plan": PIN,
        "B111": review.public_native(),
        "WM811K": {"inclusion": info, **run(data)},
    }


LOCK = "0f1dc178ca57b5755d2fc8944adbb074b3052335dd0005f6a4d7df692a9ab743"


def check_decision(z):
    n, p, r, e, g = (z[k] for k in ("n", "positive", "released", "escape", "held_good"))
    require(all(type(i) is int and i >= 0 for i in (n, p, r, e, g)))
    require(n > 0 and p <= n and e <= min(r, p) and r + g + p - e == n)
    require(
        z["miss"] == ratio(e, p)
        and z["risk_released"] == ratio(e, r)
        and z["coverage"] == r / n
    )


def audit_summary(report):
    require(digest(PLAN) == PIN and report["plan"] == PIN)
    require(
        report["B111"]
        == {
            "revision": review.REV,
            "gated": "manual",
            "files": 38031,
            "image_names": 38015,
            "annotation_names": 9,
            "official_questions_run": 0,
            "official_score": None,
            "acquired_annotations": 0,
        }
    )
    require(
        report["scope"] == "adjacent_manufacturing"
        and report["rankable"] is False
        and report["enterprise"] == "pending"
        and report["model_calls"] == 0
    )
    z = report["WM811K"]
    info = z["inclusion"]
    require(
        info["all"] == sum(v for k, v in info.items() if k != "all") == 46293
        and info["retained_fingerprint_overlap"] == 0
    )
    n, p = z["test_n"], z["test_positive"]
    require(info["eligible"] == n + z["dev_n"] and 0 < p < n and z["tail_delta"] > 0)
    methods = z["methods"]
    require(set(methods) == set(read(PLAN)["rules"]))
    anchor = methods["constant"]
    require(
        anchor["pooled"]["ap"] == p / n and anchor["development_cut"]["escape"] == p
    )
    for item in methods.values():
        q = item["pooled"]
        audit_queue(q)
        require(
            q["n"] == q["groups"] == n
            and q["positive"] == q["groups_with_positive"] == p
            and not q["mixed_groups"]
        )
        overall = item["development_cut"]
        check_decision(overall)
        require(overall["n"] == n and overall["positive"] == p)
        blocks = item["test_blocks"]
        require(len(blocks) == len(item["drop_block_ap"]) == 5)
        for b, ref, ap in zip(
            blocks, anchor["test_blocks"], item["drop_block_ap"], strict=True
        ):
            check_decision(b)
            require(b["n"] == ref["n"] and b["positive"] == ref["positive"])
            require(0 < ap <= 1 if b["positive"] < p else ap is None)
        for k in ("n", "positive", "released", "escape", "held_good"):
            require(sum(b[k] for b in blocks) == overall[k])
    require(sha(encode(report)) == LOCK)
    return {
        "B111_official_questions": 0,
        "WM811K_lots": n,
        "WM811K_tail_events": p,
        "trend_reviewed": methods["trend"]["pooled"]["review"]["5"]["reviewed"],
        "trend_hits": methods["trend"]["pooled"]["review"]["5"]["hits"],
        "rankable": False,
    }


def verify():
    return audit_summary(read(RESULT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--native",
        action="store_true",
        help="Rerun against the pinned local archives and compare all fields",
    )
    args = parser.parse_args()
    summary = verify()
    if args.native:
        require(encode(replay()) == encode(read(RESULT)))
    output(summary)

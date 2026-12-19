"""New serials, same upstream source. This is a secondary analysis, not new model sessions."""

import os
import sys
import time
from bisect import bisect_left, insort
from pathlib import Path

from v6.field import DAY
from v6.seal import private
from v8.blind import exclusive
from v11.core import digest, encode, output, read, require, sha

from v17 import field, snapshot, source
from v17.trial import R, check

LOCK = Path("data/v17/replica.json")
STAMP = R / "replica-votes.json"


def plan():
    files = [
        field.PRED,
        R / "field.json",
        Path("tools/v17/replica.py"),
        Path("tools/v17/source.py"),
        Path("tools/v17/field.py"),
        Path("tools/v17/snapshot.py"),
    ]
    return {
        "primary": check(),
        "pins": {str(p): digest(p) for p in files},
        "scope": "Secondary analysis after seeing primary results. No new calls or changes to candidate functions.",
        "frames": "8 x 32 MiB at 340006789+i*680000000. Require no serial in common with primary or B. Same horizon and features as primary.",
        "queue": "Repeat the retrospective top 5%. Also replay an arrival queue for both panels: 1 token earned per 20 arrivals, no borrowing, no future values. After 19 prior arrivals require strict top 5% empirical tail among prior/current scores including ties. Spend on arrival or carry forward.",
        "calibration": "Separate count-bin control: <=1, 2..10, 11..100 or >100 errors. Use only primary decisions whose 60-day window ended by the replica decision. Smooth (positives+1)/(n+100); report cold start. No model selection from replica.",
        "extra_spend": 0,
        "enterprise": "pending",
        "rankable": False,
    }


def verify_lock():
    require(LOCK.read_bytes() == encode(plan()))
    return digest(LOCK)


def online(rows, z):
    require(len(rows) == len(z) > 0)
    previous = []
    used = hit = uncertain = 0
    for i in sorted(range(len(rows)), key=lambda i: (rows[i]["t"], i)):
        p = z[i]
        n = len(previous) + 1
        # Before current decision, only *past* scores are visible.
        tail = n - bisect_left(previous, p)
        take = used < n // 20 and 20 * tail <= n
        insort(previous, p)
        if take:
            used += 1
            hit += rows[i]["y"]
        elif not rows[i]["tail"] and not rows[i]["y"]:
            uncertain += 1
    b = sum(x["y"] for x in rows)
    r = len(rows) - used
    return {
        "review": used,
        "hits": hit,
        "recall": field.div(hit, b),
        "precision": field.div(hit, used),
        "release": r,
        "miss": b - hit,
        "risk": (b - hit) / r,
        "unconfirmed_release": uncertain,
        "silent_upper": (b - hit + uncertain) / r,
    }


def bin_number(x):
    return sum(x[0] > v for v in (1, 10, 100))


def calibrate(dev, test):
    require(not {r["id"] for r in test} & {r["id"] for r in dev})
    ready = sorted(dev, key=lambda r: r["t"])
    groups = [[0, 0] for _ in range(4)]
    scores = [None] * len(test)
    j = cold = 0
    for i in sorted(range(len(test)), key=lambda i: test[i]["t"]):
        while j < len(ready) and ready[j]["t"] + 60 * DAY <= test[i]["t"]:
            item = ready[j]
            g = groups[bin_number(item["x"])]
            g[0] += 1
            g[1] += item["y"]
            j += 1
        n, b = groups[bin_number(test[i]["x"])]
        cold += n == 0
        scores[i] = (b + 1) / (n + 100)
    return scores, cold


def lock_predictions(root, replay=False):
    pin = verify_lock()
    target = root / "replica-votes.json"
    require(replay or (not target.exists() and not STAMP.exists()))
    meta, votes = snapshot.collect(root, source.SECOND_CACHE, source.SECOND)
    previous = read(field.PRED)
    require(set(meta["records"]) == set(previous["records"]))
    for k, r in previous["records"].items():
        require(meta["records"][k].get("receipt") == r.get("receipt"))
    meta["supplement"] = pin
    if replay:
        old = read(STAMP)
        require(old.pop("locked_ns") > 0 and old == meta and read(target) == votes)
    else:
        exclusive(target, encode(votes))
        exclusive(STAMP, encode(meta | {"locked_ns": time.time_ns()}))
    return {"valid": len(votes), "stamp": digest(STAMP)}


def combine(rows, votes):
    q = {k: [s[a["i"]] for a in rows] for k, s in votes.items()}
    for k, j in zip(field.BASES[1:], (0, 4, 6), strict=True):
        q[k] = [a["x"][j] for a in rows]
    q["constant_1pct"] = [0.01] * len(rows)
    return q


def score(root):
    primary = field.load_private(root)
    meta = read(STAMP)
    require(
        meta["supplement"] == verify_lock()
        and meta["material"] == digest(source.SECOND)
        and meta["cache"] == digest(source.SECOND_CACHE)
    )
    votes = read(root / "replica-votes.json")
    require(
        {k: sha(encode(p)) for k, p in votes.items()}
        == {k: r["commit"] for k, r in meta["records"].items() if r["status"] == "ok"}
    )
    dev, test = read(source.CACHE), read(source.SECOND_CACHE)
    require(not {r["id"] for r in test} & {r["id"] for r in dev})
    tickets = source.labels()
    early, late = [
        field.attach([r for r in group if "x" in r], tickets) for group in (dev, test)
    ]
    a = combine(early, primary)
    b = combine(late, votes)
    b["mature_count"], cold = calibrate(early, late)
    common = {r["part"] for r in early} & {r["part"] for r in late}
    return {
        "vote_pin": digest(STAMP),
        "members": len(test),
        "no_window": len(test) - meta["n_before_join"],
        "prior": meta["n_before_join"] - len(late),
        "n": len(late),
        "positives": sum(r["y"] for r in late),
        "without_tail_negative": sum(not r["tail"] and not r["y"] for r in late),
        "memory": sorted({r["memory"] for r in late}),
        "serial_overlap": 0,
        "part_overlap": len(common),
        "row_pin": sha(encode(late)),
        "cold": cold,
        "grouping": {
            k: field.concentration(late, k)
            for k in ("part", "region", "month", "proxy")
        },
        "queue_primary": {k: online(early, z) for k, z in a.items()},
        "queue_replica": {k: online(late, z) for k, z in b.items()},
        "methods": {
            k: field.report(
                late, z, k in votes or k in ("constant_1pct", "mature_count")
            )
            for k, z in b.items()
        },
        "scope": "secondary, same public source. Credits counted at decision time. No individual returned.",
        "rankable": False,
        "enterprise": "pending",
    }


if __name__ == "__main__":
    os.umask(0o077)
    op, *a = sys.argv[1:]
    if op == "freeze":
        exclusive(LOCK, encode(plan()))
    elif op in ("predict", "verify"):
        output(lock_predictions(private(a[0]), op == "verify"))
    elif op == "score":
        output(score(private(a[0])))
    else:
        raise ValueError(op)

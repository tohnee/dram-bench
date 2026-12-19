"""Post-commit local join. Public aggregates contain neither serials nor row-level predictions."""

import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from statistics import mean

from v6.field import DAY
from v6.seal import private
from v11.core import bounded, digest, encode, output, read, require, sha
from v16.metrics import rank

from v17.source import ASSETS, CACHE, directory, labels
from v17.trial import R, check

MARCH = int(datetime(2024, 3, 1, tzinfo=UTC).timestamp())
PRED = R / "predictions.json"
TH = 1 / 101
BUDGETS = (1, 5, 10)
BASES = ("constant_1pct", "count", "addresses", "recent6h")


def div(a, b):
    return a / b if b else None


def attach(history, tickets):
    rows = []
    require(len({a["id"] for a in history}) == len(history))
    for i, a in enumerate(history):
        ticket = tickets.get(a["id"])
        if ticket is not None and ticket < a["t"]:
            continue
        alarm = ticket is not None and ticket < a["t"] + 60 * DAY
        date = datetime.fromtimestamp(a["t"], UTC)
        rows.append(
            {
                **a,
                "i": i,
                "month": date.strftime("%Y-%m"),
                "y": int(alarm),
                "lead": ticket - a["t"] if alarm else None,
            }
        )
    return rows


def quota(z, y, k):
    r = rank(z, y, k)
    if not k:
        return r | {"hit_range": [0, 0]}
    cutoff = sorted(z, reverse=True)[k - 1]
    high = sum(a > cutoff for a in z)
    yes = sum(b for a, b in zip(z, y, strict=True) if a > cutoff)
    ties = [b for a, b in zip(z, y, strict=True) if a == cutoff]
    q = k - high
    return r | {
        "hit_range": [yes + max(0, q - len(ties) + sum(ties)), yes + min(q, sum(ties))]
    }


def loss(z, rows):
    require(len(z) == len(rows) > 0 and all(bounded(p, 0, 1) for p in z))
    n = len(rows)
    sent = [r for r, p in zip(rows, z, strict=True) if p <= TH]
    k = len(sent)
    b = sum(r["y"] for r in rows)
    e = sum(r["y"] for r in sent)
    u = sum(not r["y"] and not r["tail"] for r in sent)
    return {
        "release": k,
        "miss": e,
        "false_hold": n - b - k + e,
        "unconfirmed_release": u,
        "risk": div(e, k),
        "miss_rate": div(e, b),
        "silent_upper": div(e + u, k),
        "mean_probability": mean(z),
        "Brier": mean((p - r["y"]) ** 2 for r, p in zip(rows, z, strict=True)),
        "coverage": k / n,
        "net": (k - 101 * e) / n,
    }


def profile(q, rows, prob):
    require(len(rows) == len(q))
    n = len(rows)
    b = sum(r["y"] for r in rows)
    if not n:
        return None
    y = [r["y"] for r in rows]
    qs = {str(f): quota(q, y, n * f // 100) for f in BUDGETS}
    return {
        "n": n,
        "positive": b,
        "AP": qs["5"]["AP"],
        "queues": {k: {a: b for a, b in v.items() if a != "AP"} for k, v in qs.items()},
        "fixed": loss(q, rows) if prob else None,
    }


def grouped(rows, axis):
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        k = (
            r[axis]
            if axis != "proxy"
            else (r["part"], r["region"], r["t"] // (7 * DAY))
        )
        groups[k].append(i)
    return groups


def concentration(rows, axis):
    g = grouped(rows, axis)
    pos = [sum(rows[i]["y"] for i in ids) for ids in g.values()]
    return {
        "groups": len(g),
        "with_alarm": sum(x > 0 for x in pos),
        "max_alarms": max(pos),
        "largest": max(map(len, g.values())),
    }


def axis_sensitivity(rows, z, axis):
    # Recompute the queue after deletion. Groups describe shared conditions, not production lots.
    g = grouped(rows, axis)
    e = []
    for ids in g.values():
        drop = set(ids)
        if not any(rows[i]["y"] for i in ids):
            continue
        keep = [i for i in range(len(z)) if i not in drop]
        if not keep:
            continue
        q = rank([z[i] for i in keep], [rows[i]["y"] for i in keep], len(keep) // 20)
        if q["recall"] is not None:
            e.append(q["recall"])
    return {"evaluated": len(e), "recall_range": [min(e), max(e)] if e else None}


def report(rows, z, prob):
    def sub(f):
        ids = [i for i, r in enumerate(rows) if f(r)]
        return profile([z[i] for i in ids], [rows[i] for i in ids], prob)

    parts = sorted(grouped(rows, "part").values(), key=len, reverse=True)
    # Aggregate the small part numbers to avoid publishing per-unit scores.
    bulk = [v for v in parts if len(v) >= 20]
    rest = [i for v in parts if len(v) < 20 for i in v]
    if rest:
        if len(rest) < 20 and bulk:
            rest += bulk.pop()
        bulk.append(rest)
    return {
        "all": profile(z, rows, prob),
        "early": sub(lambda r: r["t"] < MARCH),
        "late": sub(lambda r: r["t"] >= MARCH),
        "by_month": {
            m: sub(lambda r, m=m: r["month"] == m)
            for m in sorted({r["month"] for r in rows})
        },
        "by_part": [
            profile([z[i] for i in ids], [rows[i] for i in ids], prob) for ids in bulk
        ],
        "drop_one_alarm_group": {
            k: axis_sensitivity(rows, z, k) for k in ("part", "region", "proxy")
        },
    }


def reserve(data):
    # Directory-only: reserve a disjoint cohort outside every downloaded compressed interval.
    from pathlib import Path

    from v17.source import SLICE, span

    used = {x["id"] for x in data}
    future = []
    with directory() as z:
        for m in z.infolist():
            if not m.filename.startswith("type_A/sn_") or not m.filename.endswith(
                ".csv"
            ):
                continue
            if any(
                m.header_offset < span(j, 0) + 4 * SLICE
                and m.header_offset + m.compress_size + 2048 > span(j, 0)
                for j in range(8)
            ):
                continue
            future.append(sha(Path(m.filename).stem.encode()))
    require(len(set(future)) == len(future) and not set(future) & used)
    return {
        "unread_member_count": len(future),
        "members_pin": sha(encode(sorted(future))),
        "read_ids_pin": sha(encode(sorted(used))),
        "unexposed_claim": False,
    }


def load_private(root):
    p = read(PRED)
    require(
        p["lock"] == check()
        and p["cache"] == digest(CACHE)
        and p["material"] == digest(ASSETS)
    )
    votes = read(root / "blind-votes.json")
    require(
        {k: sha(encode(v)) for k, v in votes.items()}
        == {k: r["commit"] for k, r in p["records"].items() if r["status"] == "ok"}
    )
    return votes


def score(root):
    votes = load_private(root)
    data = read(CACHE)
    sample = [r for r in data if "x" in r]
    require(
        len(sample) == read(PRED)["n_before_join"]
        and all(len(v) == len(sample) for v in votes.values())
    )
    rows = attach(sample, labels())
    n = len(rows)
    z = {k: [arr[r["i"]] for r in rows] for k, arr in votes.items()}
    z["constant_1pct"] = [0.01] * n
    for name, j in zip(BASES[1:], (0, 4, 6), strict=True):
        z[name] = [r["x"][j] for r in rows]
    endpoints = [a for a in rows if a["y"]]
    cohort = {
        "members": len(data),
        "excluded": dict(Counter(r["reason"] for r in data if "reason" in r)),
        "prior": len(sample) - n,
        "n": n,
        "positives": len(endpoints),
        "without_tail_negative": sum(not r["tail"] and not r["y"] for r in rows),
        "memory": dict(Counter(r["memory"] for r in rows)),
        "lead_ge_day": sum(r["lead"] >= DAY for r in endpoints),
        "lead_ge_week": sum(r["lead"] >= 7 * DAY for r in endpoints),
        "grouping": {
            k: concentration(rows, k) for k in ("part", "region", "month", "proxy")
        },
        "reserve": reserve(data),
        "row_pin": sha(encode(rows)),
    }
    return {
        "predictions": digest(PRED),
        "cohort": cohort,
        "methods": {
            k: report(rows, q, k in votes or k == "constant_1pct") for k, q in z.items()
        },
        "scope": "public DIMM alarms only, 1 observation per serial, no inferred fab lots",
        "rankable": False,
        "enterprise": "pending",
    }


if __name__ == "__main__":
    output(score(private(sys.argv[1])))

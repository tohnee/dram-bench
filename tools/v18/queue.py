"""UTC daily review with a fixed cumulative cost. This module cannot open any labels."""

from collections import defaultdict
from statistics import median

from v6.field import DAY
from v6.seal import valid
from v11.core import bounded, encode, require, sha
from v16.metrics import rank

CAPS = (1, 5, 10)
SALT = "v18-first-day"
BASE = ("count", "recent", "locations", "persistence", "null")


def ratio(a, b):
    return a / b if b else None


def schedule(records, values, pct=5, salt=SALT):
    """One indivisible review per selected ticket. Do not backfill from future days."""
    require(type(pct) is int and 0 <= pct <= 100 and len(records) == len(values))
    require(all(bounded(x, -1e16, 1e16) for x in values))
    daily = defaultdict(list)
    used = set()
    for i, (key, t) in enumerate(records):
        require(valid(key) and key not in used and type(t) is int and t % DAY == 0)
        used.add(key)
        daily[t].append(i)
    chosen = set()
    n = 0
    for t in sorted(daily):
        ids = daily[t]
        n += len(ids)
        k = n * pct // 100 - len(chosen)
        require(0 <= k <= len(ids))
        ids.sort(key=lambda i: (-values[i], sha(encode([salt, records[i][0]]))))
        chosen.update(ids[:k])
    return chosen


def outcomes(rows, chosen):
    n = len(rows)
    require(all(type(i) is int and 0 <= i < n for i in chosen))
    require(
        all(
            type(r["tail"]) is bool
            and (
                r["lead"] is None
                or type(r["lead"]) is int
                and 0 <= r["lead"] < 60 * DAY
            )
            for r in rows
        )
    )
    pos = {i for i, r in enumerate(rows) if r["lead"] is not None}
    detected = chosen & pos
    leads = [rows[i]["lead"] for i in detected]
    silent = sum(
        i not in chosen and i not in pos and not r["tail"] for i, r in enumerate(rows)
    )
    b, h, k = len(pos), len(detected), len(chosen)
    return {
        "n": n,
        "positive": b,
        "review": k,
        "released": n - k,
        "hit": h,
        "miss": b - h,
        "miss_rate": ratio(b - h, b),
        "escape_rate": ratio(b - h, n - k),
        "false_hold": k - h,
        "precision": ratio(h, k),
        "unobserved_released": silent,
        "stress_escape": ratio(b - h + silent, n - k),
        "warning_counts": {
            str(d): sum(l >= d * DAY for l in leads) for d in (1, 7, 30)
        },
        "lead_days_per_alarm": ratio(sum(leads), b * DAY),
        "median_days_detected": median(leads) / DAY if leads else None,
    }


def compare(rows, a, b):
    require(len(a) == len(b))
    yes = {i for i, r in enumerate(rows) if r["lead"] is not None}
    early = {i for i in yes if rows[i]["lead"] >= 7 * DAY}

    def table(s):
        return {
            "both": len(s & a & b),
            "only_candidate": len((s & a) - b),
            "only_control": len((s & b) - a),
            "neither": len(s - a - b),
        }

    return {"changed_reviews": len(a - b), "alarms": table(yes), "ge7": table(early)}


def controls(data):
    return {
        "count": [r["x"][0] for r in data],
        "recent": [r["x"][6] for r in data],
        "locations": [r["x"][4] for r in data],
        "persistence": [r["x"][1] for r in data],
        "null": [0] * len(data),
    }


def assess(rows, scores):
    n = len(rows)
    require(set(BASE) <= set(scores))
    records = [(r["id"], r["t"]) for r in rows]
    y = [int(r["lead"] is not None) for r in rows]
    output = {}
    for pct in CAPS:
        assignments = {k: schedule(records, z, pct) for k, z in scores.items()}
        for name, sel in assignments.items():
            record = output.setdefault(name, {"costs": {}})
            record["costs"][str(pct)] = outcomes(rows, sel)
            if pct != 5:
                continue
            z = scores[name]
            record["vs_count"] = compare(rows, sel, assignments["count"])
            record["vs_recent"] = compare(rows, sel, assignments["recent"])
            record["AP"] = rank(z, y, 0)["AP"]
            record["brier"] = None
            if name not in BASE:
                require(all(bounded(v, 0, 1) for v in z))
                record["brier"] = ratio(
                    sum((i - p) ** 2 for i, p in zip(y, z, strict=True)), n
                )
            record["review_digest"] = sha(encode(sorted(records[i][0] for i in sel)))
    return output


def opportunity(rows, pct=5):
    """After scoring, distinguish capacity limits from mistakes within each daily batch."""
    days = defaultdict(list)
    for r in rows:
        days[r["t"]].append(r)
    n = possible = early = no_slots = 0
    expected = week = 0.0
    for day in sorted(days):
        group = days[day]
        m = len(group)
        k = (n + m) * pct // 100 - n * pct // 100
        n += m
        b = sum(r["lead"] is not None for r in group)
        w = sum(r["lead"] is not None and r["lead"] >= 7 * DAY for r in group)
        possible += min(k, b)
        early += min(k, w)
        expected += b * k / m
        week += w * k / m
        no_slots += b if not k else 0
    return {
        "max_hit": possible,
        "max_week": early,
        "random_hit": expected,
        "random_week": week,
        "alarms_no_slots": no_slots,
    }

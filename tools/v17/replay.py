"""Native replays. No model calls. Controlled verification may only read original answers."""

import sys
from collections import deque

from v6.seal import private
from v11.core import encode, output, read, require

from v17 import audit, field, replica, source
from v17.trial import R


def rolling(rows, scores):
    """Posthoc fixed 128-arrival horizon. Normalise to recent scores; never inspect future arrivals."""
    q = deque(maxlen=128)
    used = 0
    indices = []
    for step, i in enumerate(
        sorted(range(len(rows)), key=lambda i: (rows[i]["t"], i)), 1
    ):
        x = scores[i]
        # Strict rank protects the review budget under massive ties.
        if used < step // 20 and 20 * (1 + sum(v >= x for v in q)) <= len(q) + 1:
            indices.append(i)
            used += 1
        q.append(x)
    hit = sum(rows[i]["y"] for i in indices)
    b = sum(r["y"] for r in rows)
    return {
        "n": len(rows),
        "positive": b,
        "review": used,
        "hits": hit,
        "miss": b - hit,
        "release": len(rows) - used,
        "risk": field.div(b - hit, len(rows) - used),
    }


def public(second):
    data = source.extract(second)
    cache = source.SECOND_CACHE if second else source.CACHE
    require(encode(data) == cache.read_bytes())
    cohort = [r for r in data if "x" in r]
    rows = field.attach(cohort, source.labels())
    tag = "replica" if second else "primary"
    report = read(R / ("secondary.json" if second else "field.json"))
    profile = report.get("cohort", report)
    require(field.sha(encode(rows)) == profile["row_pin"])
    require(
        audit.collisions(rows) == read(R / "diagnostics.json")["features"][int(second)]
    )
    preds = replica.combine(rows, {})
    other = read(R / "secondary.json")
    if second:
        dev = field.attach([r for r in read(source.CACHE) if "x" in r], source.labels())
        preds["mature_count"], cold = replica.calibrate(dev, rows)
        require(cold == other["cold"])
    for k, z in preds.items():
        require(
            encode(field.report(rows, z, k in ("mature_count", "constant_1pct")))
            == encode(report["methods"][k])
        )
        require(replica.online(rows, z) == other["queue_" + tag][k])
        require(rolling(rows, z) == read(R / "rolling.json")[tag][k])
    return {"n": len(rows), "rules": len(preds)}


def posthoc(root):
    audit.raw(root)
    out = {"posthoc": True, "new_calls": 0, "rankable": False}
    for tag, c, f in [
        ("primary", source.CACHE, "blind-votes.json"),
        ("replica", source.SECOND_CACHE, "replica-votes.json"),
    ]:
        rows = field.attach([r for r in read(c) if "x" in r], source.labels())
        preds = replica.combine(rows, read(root / f))
        if tag == "primary":
            dev = rows
        else:
            preds["mature_count"], _ = replica.calibrate(dev, rows)
        out[tag] = {k: rolling(rows, v) for k, v in preds.items()}
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["public"]:
        output([public(False), public(True)])
        require(audit.diagnostics() == read(R / "diagnostics.json"))
    elif len(sys.argv) == 3 and sys.argv[1] == "rolling":
        output(posthoc(private(sys.argv[2])))
    else:
        raise ValueError("public | rolling PRIVATE")

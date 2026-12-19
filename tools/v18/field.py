"""Link outcomes only after all candidate outputs have been committed, even for excluded rows."""

import sys
from collections import Counter

from v6.seal import private
from v11.core import digest, encode, output, read, require, sha
from v17 import field, source

from v18 import queue, trial
from v18.source import ASSETS, CACHE, R

STAMP = R / "predictions.json"
RESULT = R / "field.json"


def verify_stamp():
    meta = read(STAMP)
    require(
        meta["lock"] == trial.check()
        and meta["material"] == digest(ASSETS)
        and meta["cache"] == digest(CACHE)
    )
    return meta


def groups(rows, old_parts):
    return {
        "all": rows,
        "new_part": [r for r in rows if r["part"] not in old_parts],
        "late": [r for r in rows if r["t"] >= field.MARCH],
        "single_position": [r for r in rows if r["x"][11] == 1],
    }


def panel(rows, votes):
    scores = queue.controls(rows)
    scores.update({k: [v[r["i"]] for r in rows] for k, v in votes.items()})
    return {
        "n": len(rows),
        "positive": sum(r["y"] for r in rows),
        "available": {
            str(day): sum(r["y"] and r["lead"] >= day * source.DAY for r in rows)
            for day in (1, 7, 30)
        },
        "no_tail_negative": sum(not r["y"] and not r["tail"] for r in rows),
        "days": len({r["t"] for r in rows}),
        "parts": field.concentration(rows, "part") if rows else None,
        "proxy": field.concentration(rows, "proxy") if rows else None,
        "opportunity": queue.opportunity(rows),
        "methods": queue.assess(rows, scores),
    }


def load(root):
    meta = verify_stamp()
    expected = {
        k: r["commit"] for k, r in meta["records"].items() if r["status"] == "ok"
    }
    votes = {}
    if root is not None:
        votes = read(root / "blind-votes.json")
        require({k: sha(encode(v)) for k, v in votes.items()} == expected)
        require(all(len(v) == meta["n_before_join"] for v in votes.values()))
    previous = read(source.CACHE) + read(source.SECOND_CACHE)
    for p, stamp in [
        (source.CACHE, field.PRED),
        (source.SECOND_CACHE, field.R / "replica-votes.json"),
    ]:
        require(digest(p) == read(stamp)["cache"])
    data = read(CACHE)
    ids = {r["id"] for r in data}
    require(len(ids) == len(data) and not ids & {r["id"] for r in previous})
    candidates = [r for r in data if "x" in r]
    require(len(candidates) == meta["n_before_join"])
    old_parts = {r["part"] for r in previous if "x" in r}
    rows = field.attach(candidates, source.labels())
    return data, rows, old_parts, votes


def score(root):
    data, rows, old_parts, votes = load(root)
    return {
        "stamp": digest(STAMP),
        "members": len(data),
        "excluded": dict(Counter(r["reason"] for r in data if "reason" in r)),
        "prior": sum("x" in r for r in data) - len(rows),
        "memory": dict(Counter(r["memory"] for r in rows)),
        "serial_overlap": 0,
        "prior_parts_overlap": len(old_parts & {r["part"] for r in rows}),
        "input_patterns": len({tuple(r["x"]) for r in rows}),
        "row_pin": sha(encode(rows)),
        "panels": {
            name: panel(g, votes) for name, g in groups(rows, old_parts).items()
        },
        "rankable": False,
        "enterprise": "pending",
        "public": True,
    }


def replay():
    full = read(RESULT)
    for p in full["panels"].values():
        p["methods"] = {k: v for k, v in p["methods"].items() if k in queue.BASE}
    require(encode(score(None)) == encode(full))
    return {"controls": len(queue.BASE), "panels": len(full["panels"])}


if __name__ == "__main__":
    require(len(sys.argv) == 2)
    output(replay() if sys.argv[1] == "public" else score(private(sys.argv[1])))

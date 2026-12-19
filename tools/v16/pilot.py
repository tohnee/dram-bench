"""Offline-only scoring. Only aggregate clinical-style risk statistics leave the alarm task."""

import os
import sys
from collections import Counter

from v6.seal import private
from v8.blind import exclusive
from v11.core import digest, encode, output, read, require, sha
from v14 import inputs
from v14.panel import predict
from v15 import field

from v16 import host, metrics
from v16.trial16 import ORDER, R, check


def cohorts():
    data = read(field.CACHE)
    rows, _ = field.cohort(data)
    require(
        sha(encode(rows))
        == read("data/v15/plan.json")["public_input_commitment"]["ticket"]["sha256"]
    )
    early, late = data
    part = Counter(r[1] for r in early).most_common(1)[0][0]
    old = {r[0] for r in early}
    dev = {r[0] for r in early if r[1] == part}
    test = sorted(a for a in late if a[1] != part and a[0] not in dev)
    require(
        all(
            x["x"]["query"] == v and x["y"] == [y]
            for x, (_, _, v, y) in zip(rows, test, strict=True)
        )
    )
    keep = [i for i, r in enumerate(test) if r[0] not in old]
    require(len(keep) == 300 and sum(rows[i]["y"][0] for i in keep) == 1)
    blocks = inputs.retention()
    require(
        inputs.commit({"row": blocks})["row"]
        == read("data/v14/plan.json")["public_input_commitment"]["row"]
    )
    for k, rs in (("row", blocks), ("ticket", rows)):
        for r in rs:
            r["x"]["kind"] = k
    return rows, keep, blocks


def receipts(root):
    pin = check()
    require(digest(root / "blind.json") == pin)
    meta = {}
    code = {}
    for j, m in ORDER:
        k = f"{j}-{m}"
        req, res = root / (k + ".request"), root / (k + ".response")
        if not req.exists() or not res.exists():
            meta[k] = {"status": "incomplete" if req.exists() else "missing"}
            continue
        a, b = read(req), read(res)
        require(a["plan"] == pin and a["model"] == m and a["round"] == j)
        require(a["credits"] is False and a["ordinary"] is a["below80"] is True)
        meta[k] = {
            "request": a,
            "status": b["status"],
            "receipt": sha(encode([a, b])),
            "tokens": b.get("tokens"),
            "seconds": b["seconds"],
        }
        if b["status"] == "ok":
            require(0 < b["tokens"] <= 64000 and 0 < b["seconds"] <= 240)
            code[k] = b["text"]
            meta[k]["source"] = sha(code[k].encode())
    return meta, code


def measure(root):
    _meta, code = receipts(root)
    require(
        code
        and not (R / "host.json").exists()
        and not (root / "decisions.json").exists()
    )
    report = host.run(
        root, lambda rows: {k: predict(rows, src) for k, src in code.items()}
    )
    exclusive(R / "host.json", encode(report))


def score(root):
    meta, code = receipts(root)
    raw = read(R / "host.json")
    require(digest(root / "decisions.json") == raw["pin"])
    require(read(root / "measured.json") == raw)
    outcome = host.replay(raw)
    rows, keep, blocks = cohorts()
    base = [x["x"]["prior"] for x in rows]
    ref = {
        "event_count": metrics.ticket(rows, keep),
        "prior": metrics.ticket(rows, keep, [[a / b] for a, b in base]),
        "midrank": metrics.retention(blocks),
    }
    order = raw["decisions"]["inputs"]
    for k, src in code.items():
        v = predict([{"x": x, "y": [0]} for x in order], src)
        require(v == raw["decisions"]["votes"][k])
        t = predict(rows, src)
        b = predict(blocks, src)
        meta[k]["scores"] = {
            "ticket": metrics.ticket(rows, keep, t) if t is not None else None,
            "row": metrics.retention(blocks, b) if b is not None else None,
            "traffic": outcome["methods"][k],
        }
        meta[k]["commitments"] = {
            name: sha(encode(z)) if z is not None else None
            for name, z in (("ticket", t), ("row", b), ("traffic", v))
        }
    return {
        "plan": check(),
        "records": meta,
        "controls": ref,
        "host": outcome,
        "extra_spend_authorized": 0,
        "cross_vendor": False,
        "rankable": False,
    }


if __name__ == "__main__":
    os.umask(0o077)
    op, p = sys.argv[1:]
    if op == "measure":
        measure(private(p))
    elif op == "score":
        output(score(private(p)))
    else:
        raise ValueError(op)

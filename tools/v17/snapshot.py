"""Generate blind decisions BEFORE joining any tickets. Do not print inputs or answers."""

import os
import sys
import time

from v6.seal import private
from v8.blind import exclusive, guest
from v11.core import bounded, digest, encode, output, read, require, sha
from v12.panel import executable

from v17.source import ASSETS, CACHE
from v17.trial import LOCK, ORDER, R, check


def predict(text, rows):
    code = executable(text)
    if len(code) > 5000:
        return None
    p = []
    for i in range(0, len(rows), 96):
        block = [r["x"] for r in rows[i : i + 96]]
        a, b = (guest(code, block) for _ in range(2))
        if (
            "outputs" not in a
            or len(a["outputs"]) != len(block)
            or encode(a) != encode(b)
        ):
            return None
        for vector in a["outputs"]:
            if not (
                type(vector) is list and len(vector) == 1 and bounded(vector[0], 0, 1)
            ):
                return None
            p.append(vector[0])
    return p


def collect(root, cache=CACHE, assets=ASSETS):
    pin = check()
    require(digest(root / LOCK.name) == pin and not (root.stat().st_mode & 0o077))
    rows = [r for r in read(cache) if "x" in r]
    meta = {
        "lock": pin,
        "material": digest(assets),
        "cache": digest(cache),
        "n_before_join": len(rows),
        "records": {},
    }
    votes = {}
    for i, m in ORDER:
        key = f"{i}-{m}"
        request, response = (root / (key + "." + s) for s in ("request", "response"))
        if not request.exists() or not response.exists():
            meta["records"][key] = {"status": "absent"}
            continue
        a, r = read(request), read(response)
        require(
            a["plan"] == pin
            and a["model"] == m
            and a["round"] == i
            and a["ordinary"] is a["below80"] is True
            and a["credits"] is False
        )
        row = {
            "request": a,
            "receipt": sha(encode([a, r])),
            "status": r["status"],
            "seconds": r["seconds"],
            "tokens": r.get("tokens"),
        }
        if r["status"] == "ok":
            require(0 < r["seconds"] <= 240 and 0 < r["tokens"] <= 64000)
            p = predict(r["text"], rows)
            if p is None:
                row["status"] = "invalid"
            else:
                votes[key] = p
                row["commit"] = sha(encode(p))
        meta["records"][key] = row
        print(key, row["status"], file=sys.stderr, flush=True)
    return meta, votes


def run(root, verify=False):
    target = root / "blind-votes.json"
    lock = R / "predictions.json"
    require(
        verify
        or (
            not target.exists()
            and not lock.exists()
            and not (R / "field.json").exists()
        )
    )
    meta, votes = collect(root)
    if verify:
        old = read(lock)
        require(old.pop("locked_ns") > 0 and meta == old and read(target) == votes)
    else:
        exclusive(target, encode(votes))
        exclusive(lock, encode(meta | {"locked_ns": time.time_ns()}))
    return {"valid": len(votes), "stamp": digest(lock)}


if __name__ == "__main__":
    os.umask(0o077)
    require(len(sys.argv) == 3 and sys.argv[1] in ("predict", "verify"))
    output(run(private(sys.argv[2]), sys.argv[1] == "verify"))

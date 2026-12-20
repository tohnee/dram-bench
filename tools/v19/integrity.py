"""Verify the numeric amendment without rewriting any past answer or score."""

import json
from pathlib import Path

from v11.core import digest, read, require, sha


def restore():
    err = read("data/v19/errata.json")
    path = Path("data/dram72.jsonl")
    rows = [json.loads(s) for s in path.read_bytes().splitlines()]
    require(len(err["before"]) == 12)
    for r in rows:
        if r["capability"] == "Q":
            r.update(err["before"][r["id"]])
    old = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    require(sha(old.encode()) == err["source"])
    changed = {digest(path): err["source"]}
    for key, pin in sorted(err["old_pins"].items()):
        raw = Path(key).read_text()
        for now, was in changed.items():
            raw = raw.replace(now, was)
        require(sha(raw.encode()) == pin)
        changed[digest(Path(key))] = pin
    return changed

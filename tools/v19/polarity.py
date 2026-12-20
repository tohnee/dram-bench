"""Exploratory contrast after observing a first-option floor. No change to official answers."""

import json
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from v6.seal import private
from v11.core import digest, output, read, require

from . import offline


def diagnostic(key, margins):
    require(key.keys() == margins.keys() and len(margins) == 80)
    by = defaultdict(dict)
    pairs = defaultdict(dict)
    for i, r in key.items():
        by[r["input"]][r["flip"]] = Decimal(str(margins[i]))
        target = (r["target"] == "A") != r["flip"]
        pairs[(r["kind"], r["pair"])][target] = r["input"]
    require(len(by) == 40 and len(pairs) == 20)
    gap = {k: v[False] - v[True] for k, v in by.items()}
    xy = [(gap[p[True]], gap[p[False]]) for p in pairs.values()]
    return {
        "a": sum(m >= 0 for m in margins.values()),
        "min": min(margins.values()),
        "max": max(margins.values()),
        "directed": sum(int(a > 0) + int(b < 0) for a, b in xy),
        "ordered": sum(a > b for a, b in xy),
        "ties": sum(a == b for a, b in xy),
        "both": sum(a > 0 > b for a, b in xy),
    }


def report(root):
    data = read("results/v19/local.json")
    plan = offline.check(root, data["pin"])
    results = defaultdict(list)
    for path, h in data["receipts"].items():
        p = root / path
        require(digest(p) == h)
        header, *rows = map(json.loads, p.read_bytes().splitlines())
        require(header["weights"] == plan["weights"][header["model"]])
        key = read(root / (Path(path).parts[0] + ".key"))
        require(all((r["margin"] >= 0) == (r["choice"] == "A") for r in rows))
        results[header["model"]].append(
            diagnostic(key, {a["id"]: a["margin"] for a in rows})
        )
    return {
        "posthoc": True,
        "rankable": False,
        "source": digest(Path("results/v19/local.json")),
        "records": results,
    }


if __name__ == "__main__":
    output(report(private(sys.argv[1])))

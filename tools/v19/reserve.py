"""Create local future rounds by a predeclared rule, without issuing any prompt."""

import os
import sys
from pathlib import Path

from v6.seal import private, valid
from v11.core import digest, encode, output, read, require, sha

from . import audit, entry, panel, tasks


def inputs(rows):
    return {sha(encode(r["x"])) for r in rows}


def validate(record):
    plans = record["plans"]
    require(len(plans) == 3 and len({p["plan"] for p in plans}) == 3)
    require(
        all(
            valid(p["plan"])
            and p["contract"] == digest(panel.CONTRACT)
            and p["verifier"] == digest(Path(audit.__file__))
            and p["rankable"] is False
            and 1 <= p["attempt"] <= 32
            for p in plans
        )
    )
    require(
        record["overlap"] == 0
        and record["rankable"] is False
        and record["n"] == 870
        and record["external_custody"] is False
    )


def build(folder, local, check=False):
    root, local = private(folder), private(local)
    require(not root.stat().st_mode & 0o077 and (check or not list(root.iterdir())))
    seen = set().union(*(inputs(entry.material(s)) for s in tasks.SPLITS))
    for wave in range(3):
        seen.update(r["input"] for r in read(local / f"{wave}.key").values())
    registry = []
    attempts = []
    for wave in range(3):
        for i in range(32):
            cut = root / f"round-{wave}-{i}"
            if not check:
                cut.mkdir(mode=0o700)
                receipt = audit.freeze(cut)
                panel.blind.exclusive(cut / "receipt.json", encode(receipt))
            receipt = read(cut / "receipt.json")
            require(receipt["plan"] == digest(cut / "plan.json"))
            panel.check(cut)
            data = read(cut / "holdout.json")
            rows = tasks.make(data["seed"], "challenge")
            require(
                encode(rows) == encode(data["rows"])
                and len(rows) == 290
                and not audit.gaps(rows)
            )
            candidate = inputs(rows)
            if seen & candidate:
                continue
            seen.update(candidate)
            attempts.append(i + 1)
            registry.append(receipt)
            break
        else:
            raise ValueError("Could not separate future waves")
    result = {
        "plans": registry,
        "draws": attempts,
        "n": 870,
        "overlap": 0,
        "external_custody": False,
        "rankable": False,
        "scope": "No exact input overlap across public v19, offline A/B packets and three sealed rounds; related mechanisms persist.",
    }
    validate(result)
    return result


if __name__ == "__main__":
    os.umask(0o077)
    op, a, b = sys.argv[1:]
    require(op in ("freeze", "check"))
    output(build(a, b, op == "check"))

"""Freeze, collect one-shot program submissions, then score offline in isolated VMs."""

import os
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from v6.seal import private
from v8 import blind
from v11.core import digest, encode, output, read, require, sha
from v12.panel import executable

from . import score, tasks

CONFIGS = ("slot-a", "slot-b")
ORDER = [(i, m) for i in range(3) for m in (CONFIGS if i % 2 == 0 else CONFIGS[::-1])]
CONTRACT = Path("data/v19/contract.txt")
VENDORS = ["OpenAI", "Anthropic", "Google", "DeepSeek", "GLM", "Kimi"]
FILES = ["v19/" + k + ".py" for k in ("theory", "tasks", "dv", "score", "panel")] + [
    "v7/protocol.py",
    "v6/ddr.py",
    "v8/blind.py",
    "v8/worker.py",
    "v12/panel.py",
    "v12/timing.py",
    "v15/timing.py",
    "v15/state.py",
    "v16/eng_state.py",
    "v6/seal.py",
]


def protocol():
    return {
        "files": {k: digest(Path("tools") / k) for k in FILES},
        "contract": digest(CONTRACT),
        "configs": list(CONFIGS),
        "vendors": VENDORS,
        "budget": {
            "seconds": 240,
            "tokens": 64000,
            "tools": 0,
            "turns": 1,
            "extra_spend": 0,
        },
        "effort": "medium",
        "order": [list(r) for r in ORDER],
        "guest": "QuickJS 8 MiB, 50ms per case, fresh context, two executions",
        "split": "dev 4800B/HBM3, FIFO, PMU, Z bias. challenge 5600B/HBM4, ready-first, tREFI, RC, intermittent observations",
        "endpoint": "Both exact with witnesses. No pooling. Saturated or all zero to admission or redesign. No rank.",
        "policy": "Fresh ephemeral sessions. No retry. Unverified subscription absent. Incomplete sessions missing. No cash or API.",
        "independent_custody": False,
        "rankable": False,
    }


def freeze(root, seed=None):
    root = private(root)
    require(not root.stat().st_mode & 0o077)
    seed = secrets.randbits(128) if seed is None else seed
    rows = tasks.make(seed, "challenge")
    blind.exclusive(root / "holdout.json", encode({"seed": seed, "rows": rows}))
    plan = dict(
        protocol(),
        hidden=digest(root / "holdout.json"),
        n=len(rows),
        frozen_ns=time.time_ns(),
    )
    blind.exclusive(root / "plan.json", encode(plan))
    return plan


def check(root):
    root = private(root)
    plan = read(root / "plan.json")
    require(
        not root.stat().st_mode & 0o077
        and digest(root / "holdout.json") == plan["hidden"]
    )
    require(
        encode(plan)
        == encode(
            dict(
                protocol(),
                hidden=plan["hidden"],
                n=plan["n"],
                frozen_ns=plan["frozen_ns"],
            )
        )
    )
    return plan


def stats(values, total):
    present = [v for v in values if v is not None]
    multiple = len(present) == len(ORDER) and min(present) < max(present)
    use = (
        "missing"
        if not present
        else "admission"
        if min(present) == total
        else "redesign"
        if not max(present)
        else "diagnostic"
    )
    return {"pairs": total, "complete": values, "use": use, "discriminating": multiple}


def execute(rows, code):
    try:
        src = executable(code)
    except ValueError:
        return {}

    def test(r):
        a, b = [blind.guest(src, [r["x"]]) for _ in range(2)]
        if "outputs" in a and encode(a) == encode(b) and len(a["outputs"]) == 1:
            return a["outputs"][0]
        return None

    with ThreadPoolExecutor(3) as pool:
        return {
            r["id"]: v
            for r, v in zip(rows, pool.map(test, rows), strict=True)
            if v is not None
        }


def sealed_grade(root, pin, program, source_pin):
    # Both digests must be independently committed before joining answers.
    require(digest(root / "plan.json") == pin and digest(program) == source_pin)
    plan = check(root)
    data = read(root / "holdout.json")
    rows = tasks.make(data["seed"], "challenge")
    require(encode(rows) == encode(data["rows"]) and len(rows) == plan["n"])
    src = program.read_bytes()
    require(len(src) <= 32000 and sha(src) == source_pin)
    out = execute(rows, src.decode())
    return dict(
        plan_pin=pin,
        program=source_pin,
        votes=sha(encode(out)),
        **score.grade(rows, out),
    )


if __name__ == "__main__":
    os.umask(0o077)
    op, folder, *a = sys.argv[1:]
    root = private(folder)
    if op == "freeze":
        freeze(root)
        output({"plan": digest(root / "plan.json"), "contract": digest(CONTRACT)})
    elif op == "grade":
        pin, program, source_pin = a
        output(sealed_grade(root, pin, private(program), source_pin))
    else:
        raise SystemExit("offline freeze or grade required")

"""Post-primary offline resource sensitivity. Never overwrite the primary status."""

import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from v6.seal import private
from v8 import blind
from v11.core import digest, encode, output, read, require, sha
from v12.panel import executable
from v14.risk import valid

from v15 import pack, panel, risk

WORKER = Path(__file__).with_name("worker.py").resolve()


def spec():
    return {
        "worker": digest(WORKER),
        "runner": digest(Path(__file__)),
        "input": read(panel.LOCK)["public_input_commitment"]["maps"],
        "calls": 0,
        "primary": digest(pack.R / "scores.json"),
        "diagnostic_only": True,
        "cpu_ms": [50, 250],
        "repeats": 2,
        "memory_mib": 8,
        "sample": "same 288 public mixed patterns for all methods",
        "scoring": "no loss computed if any invalid or unstable case in that cell",
    }


def classify(a, b):
    if any(type(v) == str and v == "interrupted" for v in (a, b)):
        return "interrupted"
    if any(type(v) == str and v == "memory" for v in (a, b)):
        return "memory"
    if not all(valid(v, 1) for v in (a, b)):
        return "invalid"
    if encode(a) != encode(b):
        return "unstable"
    return "valid"


def check(root):
    plan = read(pack.D / "sensitivity.json")
    require(plan == spec() and panel.check())
    rows = pack.maps()
    require(pack.commit({"maps": rows})["maps"] == plan["input"])
    summary = {}
    for m in panel.MODELS:
        text = read(root / "calls" / f"maps-{m}.response")["text"]
        require(
            sha(text.encode())
            == read(pack.R / "scores.json")["models"][m]["maps"]["source"]
        )
        summary[m] = {}
        for ms in plan["cpu_ms"]:
            status = Counter()
            values = []
            for i in range(0, len(rows), 8):
                inputs = [{"millis": ms, "x": r["x"]} for r in rows[i : i + 8]]
                with patch.object(blind, "WORKER", WORKER):
                    a, b = (
                        blind.guest(executable(text), inputs)["outputs"]
                        for _ in range(2)
                    )
                require(len(a) == len(b) == len(inputs))
                status.update(classify(x, y) for x, y in zip(a, b, strict=True))
                values += a
            out = {"outcomes": dict(status)}
            if status["valid"] == len(rows):
                out.update(
                    predictions=values, metrics=risk.metrics("maps", rows, values)
                )
            summary[m][str(ms)] = out
            print(m, ms, dict(status), file=sys.stderr, flush=True)
    return summary


if __name__ == "__main__":
    output(check(private(sys.argv[1])) if len(sys.argv) > 1 else spec())

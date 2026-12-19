"""Post hoc execution-budget sensitivity only. Never replaces the frozen first grade."""

import json, sys, tempfile
from pathlib import Path
from v8 import blind
from v9.pilot import load_task, PUB, dump
from v9.challenge import score
from v6.seal import sha, require


def run(original):
    record = json.loads(original.read_bytes())
    parent = json.loads((PUB / "pilot.json").read_bytes())["providers"]["OpenAI"][
        "etch"
    ]
    src = record["text"]
    require(
        parent["source_hash"] == sha(src.encode())
        and parent["status"] == "invalid_or_unstable"
    )
    a, y = load_task("etch")
    base = blind.WORKER
    text = base.read_text()
    require(text.count("vm.set_time_limit(0.05)") == 1)
    observed = {}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for ms in (50, 250):
                f = Path(tmp) / "diagnostic_worker.py"
                f.write_text(
                    text.replace(
                        "vm.set_time_limit(0.05)", f"vm.set_time_limit({ms/1000})"
                    )
                )
                blind.WORKER = f
                passes = []
                for _ in range(2):
                    scores = []
                    for item in a:
                        row = blind.guest(src, [item]).get("outputs", [None])[0]
                        if not isinstance(row, list) or len(row) != len(item["query"]):
                            break
                        scores += row
                    passes.append(scores)
                measurement = {"prefix_counts": list(map(len, passes))}
                if len(passes[0]) == len(y) and passes[0] == passes[1]:
                    measurement.update(
                        predictions=passes[0], metrics=score("etch", a, y, passes[0])
                    )
                observed[str(ms)] = measurement
    finally:
        blind.WORKER = base
    return dict(
        post_hoc=True, source_hash=parent["source_hash"], memory_mib=8, ms=observed
    )


if __name__ == "__main__":
    print(dump(run(Path(sys.argv[1]))), end="")

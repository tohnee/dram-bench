"""Post-hoc local runtime sensitivity. Same candidate source; never change primary status."""

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from v10.pilot import R, blind, isolate, output, prepare, private, read, require, sha


def measure(root):
    root = private(root)
    row = read(R / "pilot.json")["providers"]["OpenAI"]["isolate"]
    require(row["status"] == "invalid_or_unstable")
    code = read(root / "calls/isolate.json")["text"]
    require(row["source_hash"] == sha(code.encode()))
    x, y, _ = prepare("isolate", root)
    out = {
        "primary_status": row["status"],
        "posthoc": True,
        "source_hash": row["source_hash"],
    }
    original = blind.WORKER.read_text()
    require(original.count("vm.set_time_limit(0.05)") == 1)
    with tempfile.TemporaryDirectory() as tmp:
        worker = Path(tmp) / "worker.py"
        for ms in [50, 500]:
            worker.write_text(
                original.replace(
                    "vm.set_time_limit(0.05)", f"vm.set_time_limit({ms / 1000})"
                )
            )
            with patch.object(blind, "WORKER", worker):
                res = [blind.guest(code, [q]) for q in x]
                result = dict(batches=len(x), returned=sum("outputs" in r for r in res))
                if result["returned"] == len(x):
                    require(res == [blind.guest(code, [q]) for q in x])
                    result["metrics"] = isolate.score(y, [r["outputs"][0] for r in res])
                out[str(ms)] = result
    return out


if __name__ == "__main__":
    output(measure(Path(sys.argv[1])))

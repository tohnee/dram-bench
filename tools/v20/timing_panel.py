"""One additional *local* DRAM task, scored separately from upstream benchmarks."""

import importlib
import json
import sys
import time
from pathlib import Path

from v8 import trial

from . import panel, runner
from .source import MODELS, V, digest, dram, load, need, save, seal, unique, verify_tree


def inputs():
    verify_tree(dram.check_archive(load(dram.LOCK)), V / "dram")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(V / "dram"))
    q, _ = runner.timing()
    q["parameters"] = {}
    for label, name in q["profiles"].items():
        spec = importlib.import_module("drampyml.memspecs." + label.split("_")[0])
        q["parameters"][label] = getattr(spec, name)
    q["scope"] = (
        "Model ticks. Every trace begins with the stock power-up state (banks precharged). Addresses omitted in commands default to zero. b, g, p, r designate bank, bank group, pseudochannel, rank. Predict the executable reference, not compliance. Reply only with the JSON object, no fences."
    )
    return json.dumps(q, sort_keys=True, allow_nan=False)


def run(home):
    need(home.is_dir() and not home.stat().st_mode & 0o077)
    q = panel.protocol()
    trial.INSTRUCTION = panel.INSTRUCTION
    msg = inputs()
    info = trial.quota()
    need(info["model_available"] == MODELS[0] and trial.covered(info))
    save(
        home / "timing.request",
        {
            "model": MODELS[0],
            "protocol": seal(q),
            "prompt": digest(msg),
            "quota": info,
            "start": time.time_ns(),
        },
    )
    out = trial.call(msg)
    save(home / "timing.response", out)
    print(out["status"], out.get("tokens"))


def regrade(home):
    a = load(home / "timing.response")
    t = load(home / "timing.request")
    need(
        t["protocol"] == seal(panel.protocol())
        and t["model"] == MODELS[0]
        and trial.covered(t["quota"])
        and t["prompt"] == digest(inputs())
    )
    r = {
        "protocol": t["protocol"],
        "model": t["model"],
        "calls": 1,
        "prompt": t["prompt"],
        "response": seal(a),
        "tokens": a.get("tokens"),
        "seconds": round(a["seconds"], 3),
        "status": a["status"],
    }
    if r["status"] == "ok":
        need(0 < r["tokens"] <= 64000 and 0 <= r["seconds"] <= 240)
        try:
            raw = json.loads(a["text"], object_pairs_hook=unique)
            r["outcome"] = runner.trace_grade(raw, runner.timing()[0]["pin"])
            r["predictions"] = raw
        except ValueError:
            r["status"] = "invalid_output"
    return r


if __name__ == "__main__":
    need(len(sys.argv) == 3 and sys.argv[1] == "subscription-only")
    run(Path(sys.argv[2]).resolve())

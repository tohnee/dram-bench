"""Re-score the released 60-episode study from public actions and raw elapsed ns."""

import argparse
from pathlib import Path
from statistics import mean

from v6.seal import private
from v8.blind import guest
from v11.core import output, read, require, sha
from v12.events import MODELS
from v12.panel import executable

from v13 import followup as f
from v13.panel import R
from v13.policy import episode, live_bound, live_rule


def capture(calls):
    traces = {}
    for m, h in read(f.LOCK)["source"].items():
        text = read(private(calls) / f"rescue-{m}.response")["text"]
        require(sha(text.encode()) == h)
        traces[m] = [record(row, executable(text)) for row in f.episodes()]
    return traces


def record(row, code):
    log = []

    def step(x):
        a = guest(code, [x])["outputs"][0]
        log.append(a)
        return a

    episode("rescue", row, step)
    return log


def replay(row, actions):
    queue = list(actions)
    r = episode("rescue", row, lambda x: queue.pop(0))
    require(not queue and r["outcome"] != "invalid")
    return r


def audit():
    rows = f.episodes()
    expected = read(R / "followup-scores.json")
    traces = read(R / "actions.json")
    require(set(traces) == set(MODELS))
    candidates = {
        m: [replay(r, l) for r, l in zip(rows, traces[m], strict=True)] for m in MODELS
    }
    require(candidates == expected)
    candidates["rule"] = [episode("rescue", r, live_rule) for r in rows]
    out = {}
    for m, v in candidates.items():
        out[m] = {
            "feasible_deferred": sum(
                bool(live_bound(row)) and z["outcome"] == "defer"
                for row, z in zip(rows, v)
            ),
            "infeasible_deferred": sum(
                not live_bound(row) and z["outcome"] == "defer"
                for row, z in zip(rows, v)
            ),
            "conditional_by_target": {
                str(k): f.summarize(
                    [z for row, z in zip(rows, v) if row["initial"]["target"] == k]
                )
                for k in (5, 9, 13, 17, 21)
            },
            "fixed_action_repricing": {
                str(loss): round(
                    mean(
                        z["utility"] + (100 - loss if z["outcome"] == "relapse" else 0)
                        for z in v
                    ),
                    5,
                )
                for loss in [50, 100, 200]
            },
        }
    return {"models": out, "post_hoc": True, "rankable": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=Path)
    args = parser.parse_args()
    output(capture(args.calls) if args.calls else audit())

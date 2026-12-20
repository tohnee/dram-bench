"""Generate public-only test packets. No credentials or inference needed."""

import json
from collections import defaultdict

from v19 import entry
from v20 import boundary, panel, timing_panel
from v20.source import MODELS, ROOT, digest, load, need, save, seal

DATA = ROOT / "data/v21"
OUT = ROOT / "results/v21"
SLOTS = dict(zip(("astra", "deepseek", "kimi"), MODELS))
SETTINGS = {"turns": 1, "tools": 0, "seconds": 240, "tokens": 64000}
SYSTEM = panel.INSTRUCTION
PLAN = DATA / "plan.json"
SIZES = {"foundation": 16, "theory": 4, "engineering": 6, "first": 10}
API_LIMIT = 48000


def json_text(data):
    return json.dumps(data, sort_keys=True, allow_nan=False)


def split(lane):
    return "dev" if lane == "foundation" else "challenge"


def packets():
    first = boundary.packet()
    yield "first-all", json_text(first)
    yield "trace-all", timing_panel.inputs()
    for lane in ("first", "engineering", "theory", "foundation"):
        source = first if lane == "first" else entry.packet(lane, split(lane))
        key = "tasks" if lane == "first" else "cases"
        rows = source[key]
        groups = {}
        if lane in ("theory", "engineering"):
            groups = {r["id"]: r["pair"] for r in entry.selection(lane, split(lane))}
        # Keep both sides of a sensitivity pair in distinct contexts.
        buckets = defaultdict(list)
        seen = set()
        for row in sorted(rows, key=lambda r: seal(["21", r["id"]])):
            g = groups.get(row["id"], row["id"])
            buckets[int(g in seen)].append(row)
            seen.add(g)
        idx = 0
        for bunch in buckets.values():
            size = SIZES[lane]
            for i in range(0, len(bunch), size):
                item = {k: v for k, v in source.items() if k not in ("pin", key)}
                item[key] = bunch[i : i + size]
                yield f"{lane}-{idx:03}", json_text({**item, "pin": seal(item)})
                idx += 1


def freeze():
    jobs = {name: digest(msg) for name, msg in packets()}
    for lane, file in [("first", "first"), ("trace", "timing")]:
        need(jobs[lane + "-all"] == load(ROOT / f"results/v20/{file}.json")["prompt"])
    return {
        "schema": "dram-bench.21.1",
        "jobs": jobs,
        "system": digest(SYSTEM),
        "slots": SLOTS,
        "budget": SETTINGS,
        "api_max_tokens": API_LIMIT,
        "protocols": {
            "astra": "Codex subscription/medium",
            "deepseek": "deepseek-flash/high",
            "kimi": "kimi-k3.1-pro/default",
        },
        "primary": "same split packets for first, foundation, theory and engineering; single first delivery, missing wrong",
        "secondary": "intact first and trace use v20 Astra receipt, no selection across formats",
        "retry": "only confirmed rejection before generation; no answer retries",
        "rankable": False,
        "enterprise": "pending",
    }


def extended():
    # Fresh identical whole-packet rerun, including Astra. Do not substitute it for the 240s run.
    a = freeze()
    return dict(
        a,
        schema="dram-bench.21.extended.1",
        budget=dict(SETTINGS, seconds=1200),
        jobs={k: v for k, v in a["jobs"].items() if k.endswith("-all")},
        primary="standalone sensitivity run; one fresh whole packet per model per task",
        secondary=None,
    )


def timed_groups():
    a = extended()
    return dict(
        a,
        schema="dram-bench.21.groups.1",
        jobs={k: v for k, v in freeze()["jobs"].items() if k.startswith("first-0")},
        primary="fresh equal 1200 second groups of ten for all three models; no replacements",
    )


def specialist():
    a = extended()
    return dict(
        a,
        schema="dram-bench.21.specialist.1",
        jobs={
            k: v for k, v in freeze()["jobs"].items() if k.split("-")[0] in entry.LANES
        },
        primary="fresh 1200 second repeat of all specialist packets across models, never best of two",
    )


if __name__ == "__main__":
    save(PLAN, freeze())
    save(DATA / "extended.json", extended())
    save(DATA / "groups.json", timed_groups())
    save(DATA / "specialist.json", specialist())

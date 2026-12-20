"""Local first-legal-tick diagnostics, outside any official suite or ranking."""

import importlib
import json
import sys
import time
from collections import Counter
from copy import deepcopy
from pathlib import Path

from v8 import trial

from . import panel, runner, timing_panel
from .source import DATA, MODELS, digest, load, need, save, seal, unique
from .source import dram as d


def shortcut():
    packet, _labels = runner.timing()
    guess = {r["id"]: [i >= 2 for i in range(len(r["ticks"]))] for r in packet["tasks"]}
    return runner.trace_grade(guess, packet["pin"])


def packet():
    source = json.loads(timing_panel.inputs())
    rows = []
    for row in source["tasks"]:
        tag = digest("v20-offset-" + row["id"])
        delta = int(tag[:6], 16) % 71 + 1
        prefix = [[t + delta, op] for t, op in row["prefix"]]
        start = prefix[-1][0] if prefix else 0
        rows.append(
            {
                "id": tag[6:14],
                "device": row["id"].split("/")[0],
                "prefix": prefix,
                "query": row["query"],
                "after": start,
            }
        )
    rows.sort(key=lambda r: r["id"])
    need(len({r["id"] for r in rows}) == 100)
    q = {
        "type": "local_first_legal_tick",
        "parameters": source["parameters"],
        "revision": source["revision"],
        "profiles": source["profiles"],
        "tasks": rows,
        "instruction": 'Predict the earliest absolute integer tick T strictly after "after" when the query is enabled in a fresh stock DRAMpyML Petri net following the given [tick,command] prefix. Check after < T <= after+1024. Return -1 if never enabled in this window. No intermediate commands. Reset state has all banks precharged. Use model ticks and supplied settings. Omitted coordinates are zero. b, g, p, r are bank, bank group, pseudochannel, rank. Reply only with a JSON object mapping all id strings to integers, no fences.',
    }
    return q | {"pin": seal(q)}


def replay():
    q = packet()
    nets = {}
    expected = {}
    for r in q["tasks"]:
        key = r["device"]
        if key not in nets:
            module = importlib.import_module("drampyml.standards." + key)
            spec = importlib.import_module("drampyml.memspecs." + key.split("_")[0])
            nets[key] = module.create_standard(
                dict(getattr(spec, q["profiles"][key]))
            ).petri_net
        net = deepcopy(nets[key])
        for t, op in r["prefix"]:
            d.issue(net, op, t)
        options = d.transitions(net, r["query"])
        expected[r["id"]] = -1
        for tick in range(r["after"] + 1, r["after"] + 1025):
            net.current_time = tick
            if any(net.can_fire_transition(i) for i in options):
                expected[r["id"]] = tick
                break
    return {
        "pin": q["pin"],
        "labels": expected,
        "revision": q["revision"],
        "devices": {r["id"]: r["device"] for r in q["tasks"]},
        "after": {r["id"]: r["after"] for r in q["tasks"]},
    }


def grade(answers, pin, labels=None):
    if labels is None:
        labels = load(DATA / "boundaries.json")
    gold = labels["labels"]
    need(
        type(answers) == dict
        and pin == labels["pin"]
        and answers.keys() == gold.keys(),
        "incomplete timing response",
    )
    by = {}
    counts = Counter()
    for k, tick in gold.items():
        ans = answers[k]
        need(type(ans) == int, "integer required")
        start = labels["after"][k]
        need(ans == -1 or start < ans <= start + 1024, "prediction outside horizon")
        dev = by.setdefault(labels["devices"][k], [0, 0])
        dev[0] += ans == tick
        dev[1] += 1
        if tick == ans:
            counts["exact"] += 1
        elif ans == -1:
            counts["missed_window"] += 1
        elif tick == -1:
            counts["spurious_window"] += 1
        elif ans < tick:
            counts["early"] += 1
        else:
            counts["late"] += 1
    return {
        "by_constructor": by,
        "counts": dict(counts),
        "total": len(gold),
        "no_window": list(gold.values()).count(-1),
        "rankable": False,
    }


def run(home):
    need(home.is_dir() and not home.stat().st_mode & 0o077)
    policy = panel.protocol()
    trial.INSTRUCTION = panel.INSTRUCTION
    q = packet()
    need(q["pin"] == load(DATA / "boundaries.json")["pin"])
    msg = json.dumps(q, sort_keys=True)
    info = trial.quota()
    need(info["model_available"] == MODELS[0] and trial.covered(info))
    save(
        home / "first.request",
        {
            "model": MODELS[0],
            "protocol": seal(policy),
            "prompt": digest(msg),
            "quota": info,
            "start": time.time_ns(),
        },
    )
    out = trial.call(msg)
    save(home / "first.response", out)
    print(out["status"], out.get("tokens"))


def regrade(home):
    q = packet()
    a = load(home / "first.response")
    t = load(home / "first.request")
    need(
        t["model"] == MODELS[0]
        and t["protocol"] == seal(panel.protocol())
        and t["prompt"] == digest(json.dumps(q, sort_keys=True))
        and trial.covered(t["quota"])
    )
    r = {
        "protocol": t["protocol"],
        "model": t["model"],
        "prompt": t["prompt"],
        "calls": 1,
        "response": seal(a),
        "tokens": a.get("tokens"),
        "seconds": round(a["seconds"], 3),
        "status": a["status"],
    }
    if r["status"] == "ok":
        need(0 < r["tokens"] <= 64000 and 0 <= r["seconds"] <= 240 and a["exit"] == 0)
        try:
            raw = json.loads(a["text"], object_pairs_hook=unique)
            r["outcome"] = grade(raw, q["pin"])
            r["predictions"] = raw
        except ValueError:
            r["status"] = "invalid_output"
    return r


if __name__ == "__main__":
    need(len(sys.argv) == 3)
    if sys.argv[1] == "freeze":
        save(Path(sys.argv[2]), replay())
    else:
        need(sys.argv[1] == "subscription-only")
        run(Path(sys.argv[2]).resolve())

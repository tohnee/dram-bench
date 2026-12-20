"""Stratified diagnostic experiment. These extra generations are never counted as first answers."""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from v20 import panel
from v20.source import bank, digest, load, need, save, seal

from .collect import body, dispatch
from .plan import API_LIMIT, DATA, SETTINGS, SYSTEM

CAP_PLAN = DATA / "caps.json"


def legacy(msg, limit):
    p = json.loads(body("deepseek", msg, limit))
    return json.dumps(
        {
            k: p[k]
            for k in ("model", "messages", "reasoning_effort", "max_tokens", "stream")
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()


def sampled(items):
    groups = defaultdict(list)
    for item in items:
        if item["finish"] == "length" and "password" not in item["id"]:
            groups[item["limit"]].append(item)
    rows = []
    for limit in sorted(groups):
        for item in sorted(groups[limit], key=lambda t: seal(["v21.cap", t["id"]]))[
            :10
        ]:
            top = min(API_LIMIT, SETTINGS["tokens"] - item["input"])
            need(top > limit)
            rows.append(
                {"id": item["id"], "base": limit, "wide": top, "prompt": item["prompt"]}
            )
    return {
        "rows": rows,
        "system": digest(SYSTEM),
        "model": "deepseek-flash",
        "reasoning_effort": "high",
        "budget": SETTINGS,
        "selection": "First 10 hashed IDs per length cap, excluding password tasks. Conditioned on past length.",
        "estimand": "stop with nonempty final, no correctness or leaderboard credit",
    }


def make(external):
    refs = {}
    for p in (external / "deepseek").glob("*.request"):
        x = load(p)
        r = load(p.with_suffix(".response"))
        need(
            r["ticket"] == seal(x)
            and x["instruction"] == digest(SYSTEM)
            and x["id"] not in refs
        )
        refs[x["id"]] = {
            "id": x["id"],
            "limit": x["limit"],
            "input": r["usage"]["prompt_tokens"],
            "finish": r["finish"],
            "prompt": x["prompt"],
        }
    need(len(refs) == 1115)
    return sampled(refs.values())


def collect(external, home, jobs):
    plan = load(CAP_PLAN)
    need(home.is_dir() and not home.stat().st_mode & 0o077 and plan == make(external))
    tasks = bank()
    path = home / "caps"
    path.mkdir(mode=0o700, exist_ok=True)
    work = []
    for i, row in enumerate(plan["rows"]):
        k = row["id"]
        msg = (
            panel.question(tasks[k])
            if row["base"] != 20000
            else load(external / "engineering" / (digest(k) + ".json"))["text"]
        )
        old = load(external / "deepseek" / (digest(k) + ".response"))
        need(
            digest(msg) == row["prompt"]
            and digest(legacy(msg, row["base"])) == old["payload"]
        )
        for arm in (("base", "wide") if i % 2 == 0 else ("wide", "base")):
            work.append(("deepseek", path, f"{i:02}-{arm}", msg, plan, None, row[arm]))
    with ThreadPoolExecutor(jobs) as pool:
        fs = [pool.submit(dispatch, *x) for x in work]
        need(all(f.result() != "rejected" for f in fs))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("external", type=Path)
    p.add_argument("home", type=Path)
    p.add_argument("--allow-paid-api", action="store_true")
    p.add_argument("--jobs", type=int, default=8)
    a = p.parse_args()
    if a.allow_paid_api:
        need(1 <= a.jobs <= 16)
        collect(a.external, a.home, a.jobs)
    else:
        save(CAP_PLAN, make(a.external))

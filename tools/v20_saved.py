"""Supplement only. No clients, credentials, purchases, or model requests.

Recheck archived first attempts with common public prompts. Different provider limits
and billing arrangements disqualify this set from the subscription-only comparison.
"""

import argparse
import itertools
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from v20 import audit, compare, native, panel, runner
from v20.source import DATA, MODELS, OUT, cv, digest, load, need, save, seal

WINDOW = "2026-12-20T21:37:00+08:00"
SOURCES = ("astra", "deepseek", "kimi")
SIDECAR = "33a617036793545ccffd70ee7f9c6c74a694509f936547360fd181770118256f"
SCOPE = DATA / "saved-plan.json"
LEDGER = DATA / "saved-replay.json"


def plan(home):
    until = int(datetime.fromisoformat(WINDOW).timestamp()) * 10**9
    keys = {
        r["id"]
        for r in audit.lines(OUT / "models.jsonl")
        if not r.get("independent_smoke")
    }
    rows = {}
    for k in sorted(keys):
        files = [p / (digest(k) + ".request") for p in locations(home)]
        if not all(f.exists() for f in files):
            continue
        tickets = [load(f) for f in files]
        if any(x["start"] > until for x in tickets):
            continue
        need(len({x["prompt"] for x in tickets}) == 1)
        rows[k] = {
            "receipts": [seal(t) for t in tickets],
            "prompt": tickets[0]["prompt"],
        }
    need(len(rows) == 42)
    return {
        "cutoff": WINDOW,
        "sources": list(SOURCES),
        "protocols": [seal(panel.protocol()), SIDECAR, SIDECAR],
        "tasks": rows,
        "selection": "retrospective, requests present by cutoff, v20 initial ledger excluding unmetered LIFO",
        "eligible_for_subscription_panel": False,
    }


def locations(home):
    return (home / "v20/responses", home / "external/deepseek", home / "external/kimi")


def input_row(group, key, card, home, locked, original):
    j = SOURCES.index(group)
    d = locations(home)[j]
    ticket = load(d / (digest(key) + ".request"))
    a = load(d / (digest(key) + ".response"))
    msg = panel.question(card)
    need(
        ticket["model"] == MODELS[j]
        and ticket["id"] == key
        and ticket["protocol"] == locked["protocols"][j]
    )
    need(
        ticket["instruction"] == digest(panel.INSTRUCTION)
        and ticket["prompt"] == digest(msg) == locked["tasks"][key]["prompt"]
    )
    need(
        ticket["input"] == original["input"]
        and seal(ticket) == locked["tasks"][key]["receipts"][j]
    )
    item = {
        "ticket": seal(ticket),
        "response": seal(a),
        "seconds": round(a["seconds"], 4),
        "tokens": a.get("tokens"),
        "state": a["status"],
    }
    if j:
        need(ticket["sender"] == group and a["ticket"] == seal(ticket))
    else:
        need(
            seal(a) == original["response"]
            and original["receipt"] == seal(ticket)
            and panel.trial.covered(ticket["quota"])
        )
    if group == "deepseek":
        limit = 4096 if card[0] == "qa" else 12288
        payload = json.dumps(
            {
                "model": "deepseek-flash",
                "messages": [
                    {"role": "system", "content": panel.INSTRUCTION},
                    {"role": "user", "content": msg},
                ],
                "reasoning_effort": "high",
                "max_tokens": limit,
                "stream": False,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        need(ticket["limit"] == limit and a["payload"] == digest(payload))
        need(
            a["http"] == 200
            and a["reply_model"] == "deepseek-flash"
            and a["usage"]["total_tokens"]
            == a["tokens"]
            == a["usage"]["prompt_tokens"] + a["usage"]["completion_tokens"]
        )
        item["output_cap"] = limit
        item["reply_model"] = a["reply_model"]
        item["finish"] = a["finish"]
    if a["status"] != "ok":
        return item, None
    if group == "kimi":
        need(
            a["exit"] == 0
            and a["reply_model"] == "k3.1-pro"
            and a["tokens"] == sum(a["usage"].values())
            and audit.sig(a["wire_sha256"])
        )
        item["reply_model"] = a["reply_model"]
    elif group == "deepseek":
        need(a["finish"] == "stop")
    else:
        need(a["exit"] == 0 and original["answer"] == digest(a["text"]))
    if j:
        need(audit.sig(a["session"]))
    need(
        type(a["tokens"]) == int
        and 0 < a["tokens"] <= 64000
        and 0 <= a["seconds"] <= 240
    )
    item["answer"] = digest(a["text"])
    return item, a["text"]


def replay(home, dest, jobs):
    frozen = load(SCOPE)
    need(plan(home) == frozen)
    tasks = runner.frozen()
    controls = compare.checked_controls()
    first = {r["id"]: r for r in audit.lines(OUT / "models.jsonl")}
    dest.mkdir(parents=True, exist_ok=True)

    def work(pair):
        key, g = pair
        target = dest / (digest(key + g) + ".json")
        if target.exists():
            return
        need(compare.eligible(controls[key]))
        card = tasks[key]
        resp = locations(home)[SOURCES.index(g)] / (digest(key) + ".response")
        deadline = time.monotonic() + 200
        while not resp.exists() and time.monotonic() < deadline:
            time.sleep(4)
        r, text = input_row(g, key, card, home, frozen, first[key])
        if text is not None:
            try:
                score = runner.grade(card, panel.answer(card, text))
            except (ValueError, native.Blocked):
                score = {"status": "invalid_output"}
            r["score"] = {
                f: score[f]
                for f in (
                    "status",
                    "passed",
                    "log_hash",
                    "metric",
                    "value",
                    "rouge2",
                    "dual_pass",
                    "stage",
                )
                if f in score
            }
        save(target, r)
        print(key, g, r["state"], r.get("score", {}).get("status"), flush=True)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(work, itertools.product(frozen["tasks"], SOURCES)))


def check_cell(g, j, row, ticket, kind):
    need(row["ticket"] == ticket and audit.sig(row["response"]))
    need(
        row.keys()
        <= {
            "ticket",
            "response",
            "seconds",
            "tokens",
            "state",
            "output_cap",
            "finish",
            "reply_model",
            "answer",
            "score",
        }
    )
    need(type(row["seconds"]) in (float, int) and row["seconds"] >= 0)
    if j == 1:
        need(
            row["reply_model"] == "deepseek-flash"
            and row["output_cap"] == (4096 if kind == "qa" else 12288)
        )
        need(row["finish"] in ("stop", "length"))
    if row["state"] != "ok":
        need(
            row["state"]
            in (
                "timeout",
                "incomplete",
                "over_budget",
                "invalid_session",
                "client_error",
                "cli_failed",
            )
        )
        need("answer" not in row and "score" not in row)
        return
    need(
        audit.sig(row["answer"])
        and 0 <= row["seconds"] <= 240
        and type(row["tokens"]) == int
        and 0 < row["tokens"] <= 64000
    )
    if g == "kimi":
        need(row["reply_model"] == "k3.1-pro")
    if g == "deepseek":
        need(row["finish"] == "stop")
    r = row["score"]
    need(
        r.keys()
        <= {
            "status",
            "passed",
            "log_hash",
            "metric",
            "value",
            "rouge2",
            "dual_pass",
            "stage",
        }
    )
    if r["status"] == "verdict":
        need(kind != "qa" and audit.sig(r["log_hash"]) and type(r["passed"]) == bool)
    elif r["status"] == "metric":
        need(
            kind == "qa"
            and r["metric"] == "BLEU-2"
            and all(
                type(r[w]) in (int, float) and 0 <= r[w] <= 1
                for w in ("value", "rouge2")
            )
        )
        need(r["dual_pass"] is (r["value"] > 0.4 and r["rouge2"] > 0.4))
    else:
        need(r.get("passed") is None)


def report(rows):
    locked = load(SCOPE)
    need(
        seal(locked)
        == "c38ea8b690c47e1ae8e2ef357bd545c08ae93593b4fca059b89bf54cb0d275fb"
    )
    need(rows.keys() == locked["tasks"].keys())
    idx = audit.index()
    primary = {r["id"]: r for r in audit.lines(OUT / "models.jsonl")}
    ref = compare.checked_controls()
    seen = set()
    for k, trial in rows.items():
        need(compare.eligible(ref[k]) and set(trial) == set(SOURCES))
        frozen = locked["tasks"][k]
        need(primary[k]["prompt"] == frozen["prompt"])
        for j, g in enumerate(SOURCES):
            x = trial[g]
            need(x["ticket"] not in seen)
            seen.add(x["ticket"])
            check_cell(g, j, x, frozen["receipts"][j], idx[k]["kind"])
        astra = trial["astra"]
        need(all(astra[key] == primary[k][key] for key in ("answer", "response")))
    groups = {}
    kinds = {idx[k]["kind"] for k in rows}
    for label in sorted(kinds | {"all_code"}):
        group = [
            v
            for k, v in rows.items()
            if idx[k]["kind"] == label or label == "all_code" and idx[k]["kind"] != "qa"
        ]
        kind = "metric" if label == "qa" else "verdict"
        comparable = [
            v
            for v in group
            if all(v[g].get("score", {}).get("status") == kind for g in SOURCES)
        ]

        def count(group, g, kind=kind):
            scores = [
                x[g]["score"]
                for x in group
                if x[g].get("score", {}).get("status") == kind
            ]
            by = Counter(
                x[g].get("score", {}).get("status", x[g]["state"]) for x in group
            )
            r = {"deliverable": len(scores), "statuses": dict(by)}
            if kind == "verdict":
                r["passed"] = sum(x["passed"] for x in scores) if scores else None
            else:
                for metric in ("value", "rouge2"):
                    r["mean_bleu2" if metric == "value" else "mean_rouge2"] = (
                        round(sum(x[metric] for x in scores) / len(scores), 6)
                        if scores
                        else None
                    )
            return r

        groups[label] = {
            "planned": len(group),
            "three_decisions": len(comparable),
            "all_attempts": {g: count(group, g) for g in SOURCES},
            "complete_cases": {g: count(comparable, g) for g in SOURCES},
        }
    return {
        "retrospective": True,
        "equal_output_limits": False,
        "subscription_only_proven": False,
        "rankable": False,
        "new_model_calls": 0,
        "groups": groups,
        "astra_changed": [
            k
            for k, v in rows.items()
            if any(
                v["astra"]["score"].get(w) != primary[k].get(w)
                for w in ("passed", "status", "value", "rouge2")
            )
        ],
    }


def publish(path):
    rows = {
        k: {g: load(path / (digest(k + g) + ".json")) for g in SOURCES}
        for k in load(SCOPE)["tasks"]
    }
    result = report(rows)
    save(
        LEDGER,
        {"adapter_sha256": cv.sha(Path(__file__)), "records": rows, "report": result},
        True,
    )
    return result


def verify():
    data = load(LEDGER)
    need(data["adapter_sha256"] == cv.sha(Path(__file__)))
    need(seal(report(data["records"])) == seal(data["report"]))
    return {"archived_shared_prompts": len(data["records"]), "rankable": False}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("action", choices=("plan", "replay", "publish", "verify"))
    a.add_argument("--home", type=Path)
    a.add_argument("--out", type=Path)
    a.add_argument("--jobs", type=int, default=2)
    x = a.parse_args()
    need(1 <= x.jobs <= 4)
    if x.action == "publish":
        print(publish(x.out))
    elif x.action == "verify":
        print(verify())
    elif x.action == "plan":
        data = plan(x.home)
        if SCOPE.exists():
            need(load(SCOPE) == data)
        else:
            save(SCOPE, data)
        print(len(data["tasks"]), seal(data))
    else:
        replay(x.home, x.out, x.jobs)

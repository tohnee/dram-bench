"""Separate, exploratory, post-hoc transfer on public Calchas logs. Only a task contract leaves the host."""

import argparse
import csv
import os
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from v6.seal import private
from v8 import blind, trial
from v11.core import bounded, digest, encode, output, read, require, sha
from v12.events import HEADER, MODELS
from v12.panel import executable

from v13.assets import source
from v13.field_lock import receipt_plan
from v13.panel import D, R

LOCK = D / "field-plan.json"
RAW = R / "field-votes.json"
DAY = 86400
PROMPT = (
    HEADER
    + """Provide a calibrated probability (return ONE number in [0,1]) for a field HBM2 error episode. The target is at least one action-required uncorrectable error (UER) logged on the same stack-ID group STRICTLY AFTER the decision and up to 24 hours later. Decisions are made on the first timestamp with any event, then the first event after each forecast window. A stack-ID group can comprise several dies. UEO is uncorrectable, action optional; CE is correctable. No physical root cause or continuous monitoring is assumed. x.now is a 13-number feature vector: six counts at the decision timestamp [CE records, UEO records, UER records, distinct banks, distinct bank-row pairs, distinct pseudochannels], then the same six counts from the PRECEDING 24h excluding the current timestamp, then number of distinct earlier timestamps in that 24h. x.train is up to 400 [vector,0-or-1] pairs with matured labels from OTHER sites strictly before this decision, possibly empty, clustered and imbalanced. All predictions made independently. Cases without a UER in the forecast window and without later follow-up through its end are censored and excluded. Optimize Brier loss (squared probability error) averaged within stack-ID group then within site then across sites. Do not assume that repeated errors indicate independent trials."""
)


def plan():
    return {
        "protocol": "HBM2 supplemental field replay",
        "sources": {
            str(q): digest(q)
            for q in (
                Path("tools/v13/field_trial.py"),
                D / "assets.json",
                Path("tools/v8/trial.py"),
                Path("tools/v8/worker.py"),
                Path("tools/v8/blind.py"),
                Path("tools/v12/events.py"),
                Path("tools/v12/panel.py"),
            )
        },
        "prompt": sha(PROMPT.encode()),
        "models": list(MODELS),
        "budget": trial.BUDGET,
        "reasoning": "medium",
        "post_hoc": True,
        "marginal_counts_seen": True,
        "rankable": False,
        "exposed_upstream": True,
        "metric": "equal sites/equal stack-SIDs/equal uncensored windows Brier; any invalid prediction = no complete score",
        "controls": ["Laplace pooled train", "constant 0.5", "UER now"],
        "horizon": DAY,
    }


def features(rows):
    return [sum(z[-1] == k for z in rows) for k in ("CE", "UEO", "UER")] + [
        len({z[:3] for z in rows}),
        len({z[:4] for z in rows}),
        len({z[0] for z in rows}),
    ]


def windows(ticks, horizon=DAY):
    times = sorted(ticks)
    end = None
    for a in times:
        if end is not None and a <= end:
            continue
        end = a + horizon
        before = [b for b in times if a - horizon <= b < a]
        x = (
            features(ticks[a])
            + features([v for b in before for v in ticks[b]])
            + [len(before)]
        )
        y = any(r[-1] == "UER" for b in times if a < b <= end for r in ticks[b])
        # Negatives need evidence of follow-up. Never expose their inclusion before that.
        ready = end if y else next((j for j in times if j >= end), None)
        yield a, x, ready, 1 if y else (0 if ready is not None else None)


def samples():
    groups = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    records = set()
    with source("calchas.csv").open(encoding="utf-8-sig") as f:
        for z in csv.DictReader(f):
            k = tuple(z[a] for a in ("Datacenter", "Server", "Name", "Stack", "SID"))
            t = int(z["Time"])
            value = tuple(
                z[a]
                for a in ("PcId", "BankGroup", "BankArray", "Row", "Col", "EccType")
            )
            counts[value[-1]] += 1
            groups[k][t].append(value)
            records.add((k, t, value))
    require(len(records) == sum(counts.values()) == 20391)
    cases = sorted(
        (a, g, x, ready, y)
        for g, events in groups.items()
        for a, x, ready, y in windows(events)
    )
    return cases, {
        "records": len(records),
        "categories": dict(counts),
        "sites": len({g[0] for g in groups}),
        "servers": len({g[:2] for g in groups}),
        "groups": len(groups),
        "stacks": len({g[:4] for g in groups}),
        "timestamp_groups": sum(map(len, groups.values())),
        "uer_times": sum(
            any(r[-1] == "UER" for r in tick)
            for h in groups.values()
            for tick in h.values()
        ),
        "physical_dies": None,
        "enterprise": "pending",
        "version": "HBM2",
    }


def inputs(cases):
    return [
        {
            "now": x,
            "train": [
                [v, label]
                for t, h, v, ready, label in cases
                if t + DAY < a and h[0] != g[0] and label is not None and ready < a
            ],
        }
        for a, g, x, _, _ in cases
    ]


def macro(cases, errors):
    groups = defaultdict(list)
    for (_, g, _, _, _), e in zip(cases, errors, strict=True):
        if e is not None:
            groups[g].append(e)
    site = defaultdict(list)
    for g, v in groups.items():
        site[g[0]].append(mean(v))
    return mean(mean(y) for y in site.values()), len(groups), len(site)


def score(cases, values):
    require(len(values) == len(cases))
    if not all(bounded(v, 0, 1) for v in values):
        return None
    e = []
    bounds = [[], []]
    for (_, _, _, _, y), v in zip(cases, values, strict=True):
        if y is None:
            e.append(None)
            low, high = sorted([v * v, (1 - v) ** 2])
        else:
            low = high = (v - y) ** 2
            e.append(low)
        bounds[0].append(low)
        bounds[1].append(high)
    v, groups, sites = macro(cases, e)
    return {
        "brier": round(v, 7),
        "sites": sites,
        "groups": groups,
        "pooled_brier": round(mean(x for x in e if x is not None), 7),
        "completion_bounds": [round(macro(cases, q)[0], 7) for q in bounds],
    }


def grade(data, src):
    try:
        code = executable(src)
    except ValueError:
        return None
    pred = []
    for i in range(0, len(data), 12):
        a, b = (blind.guest(code, data[i : i + 12]) for _ in range(2))
        if "outputs" not in a or encode(a) != encode(b):
            return None
        pred.extend(a["outputs"])
    return (
        pred if len(pred) == len(data) and all(bounded(x, 0, 1) for x in pred) else None
    )


def request(root, m):
    require(
        m in MODELS
        and plan() == read(LOCK)
        and not root.stat().st_mode & 0o077
        and not RAW.exists()
    )
    trial.MODEL = m
    q = trial.quota()
    require(
        q["ordinaryUsageAllowed"] is True
        and q["model_available"] == m
        and q["rateLimits"]["credits"]["hasCredits"] is False
    )
    request = {
        "plan": digest(LOCK),
        "model": m,
        "ordinary": True,
        "no_credits": True,
        "under_limit": True,
    }
    blind.exclusive(root / (m + ".request"), encode(request))
    res = trial.call(PROMPT)
    blind.exclusive(root / (m + ".response"), encode(res))
    print(m, res["status"], res.get("tokens"))


def evaluate(root):
    data = inputs(samples()[0])
    results = {}
    for m in MODELS:
        if not (root / (m + ".response")).exists():
            results[m] = {"status": "missing"}
            continue
        q = read(root / (m + ".request"))
        res = read(root / (m + ".response"))
        require(q["plan"] == receipt_plan(LOCK) and q["model"] == m)
        ans = {
            "request": q,
            "receipt": sha(encode([q, res])),
            "status": res["status"],
            "tokens": res.get("tokens"),
            "seconds": res["seconds"],
        }
        if ans["status"] == "ok":
            ans.update(source=sha(res["text"].encode()), votes=grade(data, res["text"]))
        results[m] = ans
    return results


def report():
    require(read(LOCK) == plan())
    cases, stats = samples()
    x = inputs(cases)
    labels = [v[-1] for v in cases]
    prior = [(1 + sum(z[1] for z in r["train"])) / (2 + len(r["train"])) for r in x]
    refs = {
        "laplace": score(cases, prior),
        "constant": score(cases, [0.5] * len(cases)),
        "repeat": score(cases, [int(r["now"][2] > 0) for r in x]),
    }
    raw = read(RAW)
    require(set(raw) == set(MODELS))
    models = {}
    for m, ans in raw.items():
        if ans["status"] != "missing":
            require(
                ans["request"]
                == {
                    "plan": receipt_plan(LOCK),
                    "model": m,
                    "ordinary": True,
                    "no_credits": True,
                    "under_limit": True,
                }
            )
        if ans["status"] == "ok":
            require(
                bounded(ans["tokens"], 1, trial.BUDGET["tokens"])
                and bounded(ans["seconds"], 0, trial.BUDGET["seconds"])
            )
        models[m] = (
            score(cases, ans["votes"])
            if ans["status"] == "ok" and ans["votes"] is not None
            else None
        )
    return {
        "audit": stats,
        "total": len(cases),
        "positive": labels.count(1),
        "negative": labels.count(0),
        "censored": labels.count(None),
        "cold_start": sum(not v["train"] for v in x),
        "models": models,
        "controls": refs,
        "rankable": False,
        "post_hoc": True,
        "public_logs": True,
        "plan": receipt_plan(LOCK),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--prompt", action="store_true")
    mode.add_argument("--request", nargs=2, metavar=("PRIVATE_DIRECTORY", "MODEL"))
    mode.add_argument("--evaluate")
    mode.add_argument("--candidate", type=Path)
    args = cli.parse_args()
    os.umask(0o077)
    if args.plan:
        output(plan())
    elif args.prompt:
        print(PROMPT)
    elif args.request:
        request(private(args.request[0]), args.request[1])
    elif args.evaluate:
        output(evaluate(private(args.evaluate)))
    elif args.candidate:
        rows, _ = samples()
        votes = grade(inputs(rows), args.candidate.read_text())
        output(score(rows, votes) if votes is not None else None)
    else:
        output(report())

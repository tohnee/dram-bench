"""One fixed task. No feature, outcome, identity or service credential in the prompt."""

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from v6.seal import private
from v8 import trial
from v8.blind import exclusive
from v11.core import digest, encode, require, sha

LOCK = Path("data/v17/plan.json")
R = Path("results/v17")
CONFIGS = ("gpt-6.3-astra", "gpt-6.2-astra")
ORDER = [(i, m) for i in range(3) for m in (CONFIGS if i % 2 == 0 else CONFIGS[::-1])]
PROMPT = """Implement one compact deterministic JavaScript function solve(x) for DRAM incident triage. Return ONLY the function, no explanation. No tools or packages. Predict [p], a one-element array with finite probability in [0,1] of a registered DIMM failure ticket in the next 60 days, for a DIMM with no prior registered alarm. A forward decision follows the first 24 hours starting from its first observed error log, not necessarily a new installation. This is a low prevalence task. No training labels are provided.
x is an array of nonnegative integers measured only during those first 24 hours:
[total logs, distinct active hours from start, distinct rank-bankgroup-bank triples, distinct bank-rows, distinct bank-row-columns, maximum logs on a single address, logs in last six hours, logs in last hour, integer minutes since last error, distinct device IDs, distinct error type strings].
Primary metric: fraction of registered positives caught reviewing the highest-risk floor(5% of cohort), ties averaged. Also report average precision, Brier, missed alarms and normal holds if releasing at p<=1/101. A single fixed function is applied independently to each DIMM in a fresh 8 MiB 50ms JS context. Keep it simple and under 5000 characters. No time, state, randomness, filesystem, I/O or network."""


def plan():
    files = [
        "tools/v17/trial.py",
        "tools/v8/trial.py",
        "tools/v8/worker.py",
        "tools/v8/blind.py",
        "tools/v12/panel.py",
        "tools/v16/metrics.py",
        "data/v6/field-lock.json",
    ]
    return {
        "version": "0.17.0",
        "files": {p: digest(Path(p)) for p in files},
        "contract": sha(PROMPT.encode()),
        "order": ORDER,
        "budget": trial.BUDGET,
        "vendors": ["OpenAI", "Anthropic", "Google", "DeepSeek", "GLM", "Kimi"],
        "schedule": "3 fresh sessions per configuration in interleaved waves; no retry; failures or unverified subscriptions stay missing. Additional providers require separate locked receipts before labels are opened.",
        "scope": "SmartMem 15516113, public Type A only, exclude all B identities, no new fab events. Labels sealed by procedure, not by an independent custodian.",
        "sampling": "8 byte stripes beginning at 6789 + i*680000000 for i=0..7, 64MiB each. Include every A csv with local header and full compressed payload inside. Match by exact serial; report exclusion funnel.",
        "entry": "Earliest log plus 86400 seconds. All history strictly before decision. One record per serial, decision+60 days <= 2024-06-01 UTC, exclude earlier tickets, ambiguous parts or mixed memory types. No post-decision feature. Ticket at decision counts, horizon exclusive.",
        "endpoints": "Captured ticket only. Pooled recall@floor(5%) primary. AP (ties pooled), 1% and 10%, Brier, release p<=1/101, miss, false hold and residual. Group by entry month and part, region and calendar overlap only proxies. Early vs late split 2024-03-01 UTC. Retain missing followup, bound silent risk. Repeats not new events.",
        "controls": "constant 1%, count, distinct addresses, recent 6h count. Do not optimize on test outcomes.",
        "extra_spend": 0,
        "rankable": False,
        "enterprise": "pending",
    }


def check():
    require(encode(plan()) == LOCK.read_bytes())
    return digest(LOCK)


def submit(root, i, m):
    pin = check()
    require(
        (i, m) in ORDER
        and digest(root / "plan.json") == pin
        and not root.stat().st_mode & 0o077
    )
    require(not (R / "panel.json").exists() and not (R / "field.json").exists())
    stem = root / f"{i}-{m}"
    trial.MODEL = m
    try:
        q = trial.quota()
        require(q["model_available"] == m and trial.covered(q))
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired):
        exclusive(
            Path(str(stem) + ".absent"), encode({"reason": "quota not confirmed"})
        )
        return
    meta = {
        "plan": pin,
        "model": m,
        "round": i,
        "ordinary": True,
        "credits": False,
        "below80": True,
        "start_ns": time.time_ns(),
    }
    exclusive(Path(str(stem) + ".request"), encode(meta))
    answer = trial.call(PROMPT)
    exclusive(Path(str(stem) + ".response"), encode(answer))
    print(i, m, answer["status"], answer.get("tokens"), flush=True)


def collect(root):
    check()
    require(not list(root.iterdir()) and not root.stat().st_mode & 0o077)
    exclusive(root / "plan.json", LOCK.read_bytes())
    for j in range(3):
        with ThreadPoolExecutor(2) as pool:
            jobs = [
                pool.submit(
                    subprocess.run,
                    [sys.executable, "-m", "v17.trial", "one", str(root), str(i), m],
                    timeout=305,
                    check=False,
                )
                for i, m in ORDER
                if i == j
            ]
            require(all(job.result().returncode == 0 for job in jobs))


if __name__ == "__main__":
    os.umask(0o077)
    op, *a = sys.argv[1:]
    if op == "freeze":
        exclusive(LOCK, encode(plan()))
    elif op == "collect":
        collect(private(a[0]))
    elif op == "one":
        submit(private(a[0]), int(a[1]), a[2])
    else:
        raise ValueError(op)

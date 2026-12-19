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

LOCK = Path("data/v18/plan.json")
R = Path("results/v18")
CONFIGS = ("gpt-6.3-astra", "gpt-6.2-astra")
ORDER = [(i, m) for i in range(3) for m in (CONFIGS if i % 2 == 0 else CONFIGS[::-1])]
PROMPT = """Implement one compact deterministic JavaScript function solve(x) for DRAM triage. Return ONLY function source, no tools, data, packages or prose. Return a one-element array [p] with finite probability p in [0,1] of a registered alarm for this serial in the 60 days starting at the decision, conditional on no earlier alarm. Low prevalence, no training labels. We can review only 5% of records (daily ranking, same unit cost). Primary endpoint: capture of alarms with at least 7 days of warning, per ALL alarms. Also report missed alarms, residual risk among released serials, AP, Brier and lead time. No repeated decisions. Use the first 24 hours starting with the first observed error; the decision is next UTC midnight at or after this window. A registered serial may span multiple physical positions. This is not a new installation assumption.
x is a 17-element array of nonnegative integers:
[total logs, number of active 1-hour bins, distinct banks, distinct bank-rows, distinct bank-row-columns, maximum logs at one address, logs in final 6 hours, logs in final hour, minutes from last log to end of observation, distinct position-device pairs, distinct error types, distinct positions, maximum logs in a bank-row, maximum logs in one bank, peak count in any aligned 10-minute bin, number of addresses with at least two logs, minutes from end of observation to decision].
Positions are CPU-channel-DIMM triples; addresses, rows and banks include position and rank. Time bins start at first log. Each solve is isolated in a fresh 8 MiB 50ms JS context. Under 5000 characters. No time, state, randomness, I/O or network."""


def plan():
    files = [
        "tools/v18/trial.py",
        "tools/v18/source.py",
        "tools/v18/snapshot.py",
        "tools/v18/queue.py",
        "tools/v18/field.py",
        "tools/v17/source.py",
        "tools/v17/field.py",
        "tools/v17/snapshot.py",
        "tools/v6/field.py",
        "results/v17/predictions.json",
        "results/v17/replica-votes.json",
        "tools/v8/trial.py",
        "tools/v8/worker.py",
        "tools/v8/blind.py",
        "tools/v12/panel.py",
        "tools/v16/metrics.py",
        "data/v6/field-lock.json",
    ]
    return {
        "version": "0.18.0",
        "files": {p: digest(Path(p)) for p in files},
        "contract": sha(PROMPT.encode()),
        "order": ORDER,
        "budget": trial.BUDGET,
        "vendors": ["OpenAI", "Anthropic", "Google", "DeepSeek", "GLM", "Kimi"],
        "schedule": "3 fresh sessions per configuration in interleaved waves; no retry; failures or unverified subscriptions stay missing. Additional providers require separate locked receipts before labels are opened.",
        "scope": "SmartMem 15516113, public Type A only, exclude all B identities, no new fab events. Labels sealed by procedure, not by an independent custodian.",
        "sampling": "8 fixed stripes at 100006789 + j*680000000, 14 x 16 MiB each. Full members only, CRC, no serial reused from v17 or type B.",
        "entry": "First log plus 24 h, rounded UP to UTC midnight. Use first 24h only. Exclude prior tickets, ambiguous part/type and incomplete calendar horizons ending after 2024-06-01 UTC. One decision. Ticket in [decision,decision+60d).",
        "endpoints": "Primary fraction of ALL registered positives reviewed >=7 days ahead at 5% cumulative slots. Per midnight spend difference of cumulative floor, no future scores. One review per record, remaining released. Break ties with v18-first-day salted ID. Compare matched decisions to count and recent. Also miss, residual, false holds, warning days (zero for misses), AP, Brier, 1/10% budgets.",
        "controls": "First day log count, last 6h count, distinct physical addresses, active hours, constant. Whole cohort primary. Sensitivities restricted to part numbers absent in eligible history caches v17, decisions from March 2024, and single position. Re-run queues within each restriction.",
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
    require(not (R / "predictions.json").exists() and not (R / "field.json").exists())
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
                    [sys.executable, "-m", "v18.trial", "one", str(root), str(i), m],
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

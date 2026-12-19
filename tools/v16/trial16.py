"""Opt-in subscription trial. This module never executes model-generated code."""

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from v6.seal import private
from v8 import trial
from v8.blind import exclusive
from v11.core import digest, encode, read, require, sha
from v12.events import MODELS
from v14 import risk
from v15.risk import TEXT

D, R = Path("data/v16"), Path("results/v16")
LOCK = D / "blind.json"
TASKS = ("ticket", "row", "traffic")
REPEATS = 3
ORDER = [
    (j, MODELS[(j + i) % len(MODELS)])
    for j in range(REPEATS)
    for i in range(len(MODELS))
]
ABSENT = {
    "Anthropic": "no verified first-party subscription route",
    "Google": "no verified subscription session",
    "GLM": "no verified included quota",
    "DeepSeek": "no verified included quota",
    "Kimi": "subscription not eligible for unattended batch",
}


def prompt():
    return (
        """Implement a deterministic JavaScript function solve(x) handling three different tasks. Branch by x.kind. Return only function source. No tools, packages, I/O, time or randomness. Each evaluation has a fresh context, 8 MiB, 50 ms CPU. All outputs are arrays of finite numeric probabilities in [0,1]. Return no more than 32000 source characters.
ticket: """
        + TEXT["ticket"]
        + """
row: """
        + risk.TEXT["row"]
        + """
traffic: """
        + risk.TEXT["traffic"]
        + """
The baseline measurements are shuffled within each configuration, held-out traffic measurements are made after your decisions. There are three independent measurement windows; predict one marginal risk per configuration. Ticket: primary average precision with ties pooled; secondary recall with a global top floor(5% of n) review budget. Row: primary fraction weak among lowest scored half per module, ties split in expectation. Traffic: primary mean Brier loss across windows. Report all probabilities even at low prevalence. No labels are available at test time."""
    )


def plan():
    files = [
        "tools/v16/" + p for p in ("trial16.py", "metrics.py", "host.py", "pilot.py")
    ]
    files += ["tools/v8/" + p + ".py" for p in ("trial", "worker", "blind")]
    files += [
        "tools/v14/" + p for p in ("risk.py", "panel.py", "inputs.py", "traffic.c")
    ]
    files += ["tools/v15/" + p + ".py" for p in ("risk", "field")]
    files += [
        "data/v15/plan.json",
        "data/v14/plan.json",
        "data/v14/primary-assets.json",
        "tools/v12/panel.py",
        "tools/v6/seal.py",
        "tools/v10/core.py",
        "tools/v11/core.py",
        "tools/v12/events.py",
        "data/v6/field-lock.json",
    ]
    return {
        "version": "0.16.0",
        "files": {f: digest(Path(f)) for f in files},
        "provider": "OpenAI",
        "unfilled": ABSENT,
        "models": list(MODELS),
        "budget": trial.BUDGET,
        "effort": "medium",
        "prompt_sha256": sha(prompt().encode()),
        "rounds": REPEATS,
        "schedule": [[j, m] for j, m in ORDER],
        "unit": "one tool-free function per fresh session for all three tasks, three rounds; no retries or adaptive selection",
        "blindness": "contract only. Public DDR4 evidence seen by designers, no novelty claim. Fresh traffic measured after committed predictions. No private material sent.",
        "ticket": "Exclude all v6 eligible serials. Global AP and top 5% recall; full 561 overlapping sensitivity only. Log count and dev prior controls.",
        "row": "Same source cohort as v14. Macro fraction weak in released half by module, ties fractional. Compare within-block midranks.",
        "traffic": "36 configurations, balanced worker counts within geometry. Three follow-ups. Primary mean Brier over all three. Linear extrapolation baseline. One host only.",
        "policy": "Fixed review budget; secondary release p<=1/9; fail entire track on invalid or unstable prediction. Missing stays missing. Do not pool endpoints or count repeated windows as new incidents.",
        "inference": "All repeats and range per configuration. No ranking or confirmatory test without independent sources and multiple vendors.",
        "enterprise": "pending",
        "rankable": False,
        "extra_spend": 0,
    }


def check():
    require(read(LOCK) == plan())
    return digest(LOCK)


def submit(root, j, m):
    lock = check()
    require((j, m) in ORDER and digest(root / "blind.json") == lock)
    require(not root.stat().st_mode & 0o077 and not (R / "pilot.json").exists())
    trial.MODEL = m
    stem = root / f"{j}-{m}"
    try:
        q = trial.quota()
        require(
            q["ordinaryUsageAllowed"] is True
            and q["model_available"] == m
            and trial.covered(q)
        )
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired):
        exclusive(
            Path(str(stem) + ".absent"),
            encode({"round": j, "model": m, "reason": "quota not confirmed"}),
        )
        print(j, m, "not dispatched", flush=True)
        return
    request = {
        "plan": lock,
        "round": j,
        "model": m,
        "start": time.time_ns(),
        "ordinary": True,
        "credits": False,
        "below80": True,
    }
    exclusive(Path(str(stem) + ".request"), encode(request))
    res = trial.call(prompt())
    exclusive(Path(str(stem) + ".response"), encode(res))
    print(j, m, res["status"], res.get("tokens"), flush=True)


def collect(root):
    require(not list(root.iterdir()) and not root.stat().st_mode & 0o077)
    check()
    exclusive(root / "blind.json", LOCK.read_bytes())
    for j in range(REPEATS):
        with ThreadPoolExecutor(max_workers=len(MODELS)) as pool:
            jobs = [
                pool.submit(
                    subprocess.run,
                    [sys.executable, "-m", "v16.trial16", "one", str(root), str(i), m],
                    timeout=305,
                    check=False,
                )
                for i, m in ORDER
                if i == j
            ]
            require(all(x.result().returncode == 0 for x in jobs))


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

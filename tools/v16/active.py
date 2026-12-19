"""Sequential purchase of real X50 timings. Accounting only; no production decisions."""

from collections import Counter
from pathlib import Path

from v11.core import digest, encode, output, read, require, sha

RAW = Path("results/v14/trace.json")
PIN = "a8b4260709db4da981daf70a50649667dcfe6b2d31409e29a48ead5af760b6d1"
RESULT = Path("results/v16/active.json")
STOP = ("release", "hold", "defer")


def panel(records):
    """Only use real public timings. Per-probe corruption attribution is unavailable."""
    require(len(records) == 144)
    windows = [{}, {}]
    anchors = {}
    for pos, (w, i, solo, f, times, errors) in enumerate(records):
        require(
            type(w) is int
            and w == pos // 72
            and type(i) is int
            and 0 <= i < 72
            and i not in windows[w]
        )
        require(type(errors) is int and errors == 0 and type(solo) is int and solo > 0)
        require(type(f) in (float, int) and f in (1.5, 2, 2.5, 3, 4, 5))
        require(anchors.setdefault(i, (solo, f)) == (solo, f))
        require(len(times) == 5 and all(type(t) is int and t > 0 for t in times))
        windows[w][i] = times
    return [
        (anchors[i][0] * anchors[i][1], windows[0][i], windows[1][i]) for i in range(72)
    ]


def adaptive(bits, left):
    """Stop when two observations agree strongly enough. Abstain on unresolved conflicts."""
    if sum(bits) >= 2:
        return "hold"
    if len(bits) >= 2 and not any(bits):
        return "release"
    return "buy" if left else "defer"


def complete(bits, left):
    if left:
        return "buy"
    return "hold" if sum(bits) >= 2 else "release"


def play(policy, budget, limit, available):
    """Policy receives only the purchased binary prefix and current balance."""
    require(type(budget) is int and 0 <= budget <= 5)
    bits = ()
    ns = 0
    while True:
        action = policy(bits, budget - len(bits))
        require(type(action) is str and action in (*STOP, "buy"))
        if action != "buy":
            return {
                "action": action,
                "spent": len(bits),
                "ns": ns,
                "conflict": len(set(bits)) > 1,
            }
        require(len(bits) < budget)
        t = available[len(bits)]
        require(type(t) is int and t > 0)
        ns += t
        bits += (int(t > limit),)


def rate(num, den):
    return num / den if den else None


def score(policy, budget, cases):
    # Collect decisions before inspecting any window-2 outcomes.
    decisions = [play(policy, budget, l, t) for l, t, _ in cases]
    c = Counter()
    for d, (limit, _, later) in zip(decisions, cases, strict=True):
        bad = sum(t > limit for t in later) >= 2
        c[d["action"] + ("_bad" if bad else "_good")] += 1
    cells = {a + "_" + y: c[a + "_" + y] for a in STOP for y in ("bad", "good")}
    released = c["release_bad"] + c["release_good"]
    positives = sum(c[a + "_bad"] for a in STOP)
    conflict = [r for r in decisions if r["conflict"]]
    return {
        "budget_each": budget,
        "n": len(cases),
        "positive": positives,
        "no_anomaly": len(cases) - positives,
        "purchases": sum(r["spent"] for r in decisions),
        "spent_histogram": [sum(d["spent"] == i for d in decisions) for i in range(6)],
        "measured_kernel_ns": sum(d["ns"] for d in decisions),
        "conflicts": len(conflict),
        "conflicts_deferred": sum(r["action"] == "defer" for r in conflict),
        "cells": cells,
        "deferred": c["defer_bad"] + c["defer_good"],
        "coverage": rate(released, len(cases)),
        "risk_released": rate(c["release_bad"], released),
        "miss_bad": rate(c["release_bad"], positives),
        "held_good_rate": rate(c["hold_good"], len(cases) - positives),
        "decisions_sha256": sha(encode(decisions)),
    }


def replay():
    require(digest(RAW) == PIN)
    cases = panel(read(RAW)["records"])
    policies = {
        "always_release": (lambda b, l: "release", 0),
        "defer_all": (lambda b, l: "defer", 0),
        "full": (complete, 5),
        **{f"adaptive_{b}": (adaptive, b) for b in (1, 2, 3, 5)},
    }
    rows = {k: score(p, b, cases) for k, (p, b) in policies.items()}
    require(
        rows["full"]["cells"]["release_bad"] + rows["full"]["cells"]["hold_good"] == 11
    )
    return {
        "source_sha256": PIN,
        "hosts": 1,
        "posthoc": True,
        "production_authority": False,
        "rankable": False,
        "model_calls": 0,
        "strategies": rows,
    }


def verify():
    current = replay()
    require(encode(current) == encode(read(RESULT)))
    z = current["strategies"]["adaptive_3"]
    return {
        "hosts": 1,
        "episodes": z["n"],
        "probes_at_three": z["purchases"],
        "escaped_at_three": z["cells"]["release_bad"],
        "rankable": False,
    }


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--emit", action="store_true")
    output(replay() if cli.parse_args().emit else verify())

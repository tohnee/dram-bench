"""Flag saturation and inspect decision-level differences without inventing cross-vendor ranks."""

import argparse
import csv
import io
from v6.seal import read, require
from v9.pilot import PUB, PLAN, dump
from v9 import stress
from v9.challenge import ratio


def flag(exact, n, control=None):
    require(type(n) == int and n > 0)
    if exact is None:
        return "incomplete"
    require(type(exact) == int and 0 <= exact <= n)
    require(control is None or type(control) == int and 0 <= control <= n)
    if control == n:
        return "constant_reaches_ceiling"
    if exact == n:
        return "observed_ceiling"
    if exact == 0:
        return "observed_floor"
    return "variation_within_submission"


def comparison(costs, choices, allowed):
    # Look at every constant, pick the best observed geometric mean as a post hoc challenge.
    baselines = {k: ratio(costs, [k] * len(costs), allowed) for k in allowed}
    metrics = ratio(costs, choices, allowed)
    k = min(allowed, key=lambda j: baselines[j]["geomean"])
    delta = [v[x] - v[k] for v, x in zip(costs, choices, strict=True)]
    return dict(
        best_observed_constant=k,
        baseline=baselines[k],
        candidate=metrics,
        win=sum(i < 0 for i in delta),
        tie=delta.count(0),
        loss=sum(i > 0 for i in delta),
        cycle_delta=delta,
        flag=flag(metrics["exact"], len(delta), baselines[k]["exact"]),
    )


def stress_rows(plans):
    gold = read(stress.LOCK)["optima"]
    for i, (x, g, p) in enumerate(zip(stress.cases(), gold, plans, strict=True), 1):
        value = stress.outcome(x, p)
        require(value is None or value <= g["best"])
        yield dict(
            case=i,
            tier=(i - 1) // 8 + 1,
            feasible=int(value is not None),
            optimal=int(value == g["best"]),
            earned=value or 0,
            best=g["best"],
            loss=g["best"] - (value or 0),
        )


def ledger():
    plans = read(stress.OUT)["providers"]["OpenAI"]["plans"]
    out = io.StringIO()
    rows = list(stress_rows(plans))
    w = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()


def review():
    from v9.evidence import controller_cases

    rows = controller_cases()
    pilot = read(PUB / "pilot.json")["providers"]["OpenAI"]
    p = pilot["controller"]["predictions"]
    repair = pilot["repair"]["metrics"]
    expansion = read(stress.OUT)["providers"]["OpenAI"]["metrics"]
    return dict(
        exploratory=True,
        independent_frontier_pairs=0,
        between_model_discrimination=None,
        repair=flag(repair["exact"], repair["n"]),
        advanced=[flag(k["exact"], k["n"]) for k in expansion["tiers"]],
        etch=(
            flag(None, read(PLAN)["tasks"]["etch"]["n"])
            if pilot["etch"]["status"] != "ok"
            else "continuous"
        ),
        cmp="continuous",
        mcx=comparison(rows[:12], p[:12], range(6)),
        decode=comparison(rows[12:14], p[12:14], range(6)),
        fixed_map=comparison(rows[14:], p[14:], [0, 1, 4]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", action="store_true")
    print(ledger() if parser.parse_args().csv else dump(review()), end="")

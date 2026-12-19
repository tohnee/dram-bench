"""Second, separately frozen public challenge after saturation of the small two-bank task."""

from pathlib import Path
import argparse, json, os, random
from v6.seal import encode, sha, require
from v8 import blind, trial
from v9.challenge import HEADER
from v9.pilot import dump

LOCK = Path("data/v9/stress.json")
OUT = Path("results/v9/stress.json")
PROMPT = (
    HEADER
    + """Optimize a DRAM repair plan. You receive x={n,r,c,budget,now,future,start}.
4 banks, n local rows per bank, n column indices shared across the 4 banks. Return 5 arrays in one
array [bank0Rows,bank1Rows,bank2Rows,bank3Rows,sharedColumns]. Arrays hold distinct zero-based
line indices from 0 through n-1. At most r rows per bank, c columns, and budget lines TOTAL.
A cell [bank,row,column] is covered if its local row OR its shared column is selected. Cover all
cells in now. start is one feasible plan you may freely change. No later repairs. future contains
[positive weight,array of cells] pairs. Maximize sum of weights of scenarios where EVERY cell is
covered. n=8..20, r=2..3, c=2..4, budget=6..11, 28..64 scenarios of 1..3 cells. Use a bounded
deterministic optimizer. Full exact search may be too expensive. Partial reward for feasible plans
relative to a separate exact oracle. Infeasible plans earn zero. No tie breaker."""
)


def cases(seed=99173011):
    rng = random.Random(seed)
    for n, r, c, budget, count in [
        (8, 2, 2, 6, 28),
        (13, 2, 3, 8, 44),
        (20, 3, 4, 11, 64),
    ]:
        for j in range(8):

            def cell():
                return [rng.randrange(4), rng.randrange(n), rng.randrange(n)]

            start = [rng.sample(range(n), 1) for _ in range(4)] + [
                rng.sample(range(n), 1 + j % 2)
            ]
            now = []
            while len(now) < 3 + j % 5:
                b, i, k = cell()
                if (i in start[b] or k in start[4]) and [b, i, k] not in now:
                    now.append([b, i, k])
            future = [
                [
                    rng.randint(1, 12),
                    [cell() for _ in range(rng.choice([1, 1, 2, 2, 3]))],
                ]
                for _ in range(count)
            ]
            yield dict(
                n=n, r=r, c=c, budget=budget, now=now, start=start, future=future
            )


def outcome(x, p):
    if not isinstance(p, list) or len(p) != 5:
        return None
    for k, v in enumerate(p):
        if (
            not isinstance(v, list)
            or len(v) > (x["c"] if k == 4 else x["r"])
            or any(type(i) != int or not 0 <= i < x["n"] for i in v)
            or len(set(v)) != len(v)
        ):
            return None

    def ok(points):
        return all(i in p[b] or j in p[4] for b, i, j in points)

    if sum(map(len, p)) > x["budget"] or not ok(x["now"]):
        return None
    return sum(w for w, points in x["future"] if ok(points))


def exact(x):
    import numpy as np
    from scipy.optimize import milp, LinearConstraint, Bounds

    n = x["n"]
    m = n * 5 + len(x["future"])
    rows = []
    upper = []

    def row():
        a = np.zeros(m)
        rows.append(a)
        return a

    for k in range(5):
        row()[k * n : (k + 1) * n] = 1
        upper.append(x["r"] if k < 4 else x["c"])
    row()[: n * 5] = 1
    upper.append(x["budget"])
    weights = np.zeros(m)
    for idx, (w, points) in enumerate([(0, x["now"])] + x["future"]):
        z = n * 5 + idx - 1
        if idx:
            weights[z] = -w
        for b, i, j in points:
            a = row()
            a[b * n + i] = a[4 * n + j] = -1
            if idx:
                a[z] = 1
            upper.append(0 if idx else -1)
    result = milp(
        weights,
        integrality=np.ones(m),
        bounds=Bounds(0, 1),
        constraints=LinearConstraint(rows, -np.inf, upper),
        options={"mip_rel_gap": 0.0, "time_limit": 90},
    )
    require(result.success and result.mip_gap < 1e-7)
    plan = [[j for j in range(n) if result.x[k * n + j] > 0.5] for k in range(5)]
    best = outcome(x, plan)
    require(
        best is not None
        and abs(best + result.fun) < 1e-6
        and abs(best + result.mip_dual_bound) < 1e-5
    )
    return dict(best=best, witness=plan)


def grade(inputs, gold, plans):
    require(type(plans) == list and 0 < len(plans) == len(inputs) == len(gold))

    def stats(scores, best):
        return dict(
            n=len(best),
            feasible=sum(s is not None for s in scores),
            exact=sum(s == b for s, b in zip(scores, best)),
            earned=sum(v or 0 for v in scores),
            possible=sum(best),
            weight_score=sum(v or 0 for v in scores) / sum(best) if sum(best) else None,
        )

    v = [outcome(x, p) for x, p in zip(inputs, plans)]
    require(all(s is None or s <= b for s, b in zip(v, gold)))
    return dict(
        overall=stats(v, gold),
        tiers=[stats(v[i : i + 8], gold[i : i + 8]) for i in range(0, len(v), 8)],
    )


def contract():
    return dict(
        inputs=sha(encode(list(cases()))),
        prompt=sha(PROMPT.encode()),
        budget=trial.BUDGET,
        model=trial.MODEL,
        reasoning="medium",
        primary="weight_score",
        phase="post-calibration",
        independent_trials=1,
    )


def freeze():
    a = list(cases())
    optimal = [exact(x) for x in a]
    g = [r["best"] for r in optimal]
    return dict(
        **contract(), optima=optimal, start=grade(a, g, [x["start"] for x in a])
    )


def collect(dest):
    require(
        not dest.resolve().is_relative_to(Path.cwd().resolve()) and not dest.exists()
    )
    plan = json.loads(LOCK.read_bytes())
    require(contract().items() <= plan.items())
    os.umask(0o077)
    q = trial.quota()
    require(q["ordinaryUsageAllowed"] and q["model_available"] == trial.MODEL)
    with dest.open("xb") as f:
        f.write(encode(dict(manifest=sha(LOCK.read_bytes()), raw=trial.call(PROMPT))))


def execute(a, src):
    require(isinstance(src, str) and 0 < len(src) <= 32000)
    plans = []
    # Isolate each instance so one exception does not erase all other measurements.
    for x in a:
        z = blind.guest(src, [x]).get("outputs", [None])[0]
        again = blind.guest(src, [x]).get("outputs", [None])[0]
        plans.append(z if z == again and outcome(x, z) is not None else None)
    return plans


def release(dest):
    data = json.loads(dest.read_bytes())
    require(data["manifest"] == sha(LOCK.read_bytes()))
    r = data["raw"]
    obs = {
        k: r[k] for k in ("status", "tokens", "seconds", "response_sha256") if k in r
    }
    if r["status"] == "ok":
        obs["source_hash"] = sha(r["text"].encode())
        a = list(cases())
        g = [x["best"] for x in json.loads(LOCK.read_bytes())["optima"]]
        plans = execute(a, r["text"])
        obs.update(plans=plans, metrics=grade(a, g, plans))
    return dict(
        manifest=data["manifest"],
        providers={k: obs if k == "OpenAI" else None for k in trial.WIRES},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="op", required=True)
    for action in ("prompt", "freeze", "replay"):
        sub.add_parser(action)
    for action in ("measure-subscription", "release", "grade", "grade-js"):
        sub.add_parser(action).add_argument("file", type=Path)
    arg = p.parse_args()
    if arg.op == "prompt":
        print(PROMPT)
    if arg.op == "freeze":
        print(dump(freeze()), end="")
    if arg.op == "measure-subscription":
        collect(arg.file)
    if arg.op == "release":
        print(dump(release(arg.file)), end="")
    if arg.op == "replay":
        expected = json.loads(LOCK.read_bytes())["optima"]
        require([exact(x)["best"] for x in cases()] == [r["best"] for r in expected])
        print("v9 stress optima OK")
    if arg.op in ("grade", "grade-js"):
        a = list(cases())
        g = [x["best"] for x in json.loads(LOCK.read_bytes())["optima"]]
        plans = (
            execute(a, arg.file.read_text())
            if arg.op == "grade-js"
            else json.loads(arg.file.read_bytes())
        )
        print(dump(grade(a, g, plans)))

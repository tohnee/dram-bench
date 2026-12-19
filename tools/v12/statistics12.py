"""Public primary analysis. Permute paired task differences, never individual hidden probes."""

from fractions import Fraction
from itertools import combinations, product
from statistics import mean

from v6.seal import valid
from v7.panel import holm
from v8 import trial
from v11.core import bounded, digest, output, read, require, sha

from v12 import panel
from v12.events import MODELS, TASKS, R


def flip(diffs):
    require(diffs)
    obs = abs(sum(diffs))
    return sum(
        abs(sum(a * b for a, b in zip(diffs, signs))) >= obs
        for signs in product((-1, 1), repeat=len(diffs))
    ) / 2 ** len(diffs)


def summary(points, groups):
    require(
        type(points) == list
        and len(points) == len(groups) > 0
        and all(bounded(t, 0, 1) for t in points)
    )
    return {
        "n": len(points),
        "rate": mean(points),
        "perfect": sum(t == 1 for t in points),
        "groups": {
            k: mean(x for x, g in zip(points, groups) if g == k)
            for k in sorted(set(groups))
        },
    }


def compare(tasks, scores):
    pairs = []
    for a, b in combinations(scores, 2):
        deltas = {}
        counts = {}
        for k in tasks:
            x, y = scores[a][k], scores[b][k]
            if x is None or y is None:
                continue
            d = [Fraction(str(u)) - Fraction(str(v)) for u, v in zip(x, y, strict=True)]
            deltas[k] = mean(d)
            counts[k] = {
                "higher": sum(i > 0 for i in d),
                "lower": sum(i < 0 for i in d),
                "equal": d.count(0),
            }
        pairs.append(
            {
                "left": a,
                "right": b,
                "matched": len(deltas),
                "case_directions": counts,
                "task_deltas": {k: float(v) for k, v in deltas.items()},
                "p": flip(list(deltas.values())) if deltas else None,
            }
        )
    # Keep the family size fixed if a comparison is missing.
    for q, t in zip(holm([p["p"] if p["p"] is not None else 1 for p in pairs]), pairs):
        t["holm"] = q if t["p"] is not None else None
    return pairs


def analyze(raw, plan):
    require(raw["plan"] == digest(panel.PLAN) and plan["files"] == panel.fingerprint())
    require(plan["models"] == list(MODELS) and set(raw["models"]) == set(MODELS))
    require(
        plan["budget"] == trial.BUDGET
        and plan["rankable"] is False
        and plan["enterprise"] == "pending"
    )
    require(set(plan["tasks"]) == set(TASKS) and plan["source"]["unique"] == 240)
    require(
        all(valid(p) for p in plan["packets"].values())
        and plan["packets"]["trial"] != plan["packets"]["reserve"]
    )
    require(
        plan["reasoning"] == "medium"
        and plan["quickjs"] == {"passes": 2, "milliseconds": 50, "MiB": 8}
    )
    require(
        plan["rotation"]
        == [
            [k, MODELS[(i + j) % len(MODELS)]]
            for i, k in enumerate(TASKS)
            for j in range(len(MODELS))
        ]
    )
    require(
        plan["source"]["reserve"]
        == dict.fromkeys(["repair", "swap", "refresh", "lane"], 24)
    )
    require(plan["source"]["trial"] == dict.fromkeys(TASKS[:-1], 48))
    result = {}
    paired = {m: {} for m in MODELS}
    signed = set()
    for k in TASKS:
        s = plan["tasks"][k]
        require(s["prompt"] == sha(panel.prompt(k).encode()) and valid(s["cases"]))
        n = s["examples"]
        groups = s["groups"]
        require(n == len(groups) == (29 if k == "bank" else 48))
        mrows = {}
        matrix = []
        for m, records in raw["models"].items():
            require(set(records) == set(TASKS))
            r = records[k]
            q = r["request"]
            require(type(q["started"]) == int and q["started"] > 0)
            require(
                q["covered"] is True
                and q["requested"] == m
                and q["task"] == k
                and q["prompt"] == s["prompt"]
            )
            require(valid(r["receipt"]) and r["receipt"] not in signed)
            signed.add(r["receipt"])
            if r["status"] != "ok":
                require(
                    r["status"] in ("timeout", "over_budget", "invalid_session")
                    and "points" not in r
                )
                paired[m][k] = None
                mrows[m] = {"status": r["status"]}
                continue
            require(
                valid(r["source"])
                and bounded(r["seconds"], 0, trial.BUDGET["seconds"])
                and bounded(r["tokens"], 1, trial.BUDGET["tokens"])
            )
            pts = r["points"]
            require(k == "bank" or set(pts) <= {0, 1})
            require(
                all(type(r[t]) == int and r[t] >= 0 for t in ("unstable", "invalid"))
            )
            require(r["unstable"] + r["invalid"] <= pts.count(0))
            mrows[m] = dict(
                status="ok",
                invalid=r["invalid"],
                unstable=r["unstable"],
                **summary(pts, groups),
            )
            paired[m][k] = pts
            matrix.append(pts)
        rows = list(zip(*matrix, strict=True))
        result[k] = {
            "models": mrows,
            "control": summary(s["control"], groups),
            "complete_panel": len(matrix) == len(MODELS),
            "all_perfect": sum(min(t) == 1 for t in rows),
            "all_zero": sum(max(t) == 0 for t in rows),
            "different": sum(len(set(t)) > 1 for t in rows),
            "observed_models": len(matrix),
        }
    return {
        "tasks": result,
        "pairs": compare(TASKS, paired),
        "requests": len(signed),
        "trials_scored": sum(r["observed_models"] for r in result.values()),
        "rankable": False,
        "enterprise": "pending",
        "cross_vendor_pairs": 0,
        "absent": [n for n in trial.WIRES if n != "OpenAI"],
    }


if __name__ == "__main__":
    output(analyze(read(R / "panel.json"), read(panel.PLAN)))

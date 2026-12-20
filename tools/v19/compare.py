"""Triage measurement sensitivity without inferring a winner."""

from itertools import combinations

from v6.seal import valid
from v11.core import require

from . import tasks


def classify(waves, n):
    require(type(n) == int and n > 0 and type(waves) == list and len(waves) == 3)
    require(all(type(row) == list and len(row) == 2 for row in waves))
    scores = [v for pair in waves for v in pair]
    require(all(v is None or (type(v) == int and 0 <= v <= n) for v in scores))
    delta = [None if None in row else row[0] - row[1] for row in waves]
    if None in scores:
        use = "incomplete"
    elif min(scores) == n:
        use = "admission"
    elif max(scores) == 0:
        use = "floor"
    elif not any(delta):
        use = "tied"
    elif min(delta) > 0 or max(delta) < 0:
        use = "consistent_gap"
    else:
        use = "unstable"
    return {"use": use, "delta": delta, "pairs_per_wave": n, "rankable": False}


def contrast(local):
    models = local["models"]
    return [
        {
            "slots": [a, b],
            "diagnostics": {
                k: classify(
                    [
                        [left, right]
                        for left, right in zip(
                            models[a]["by_kind"][k],
                            models[b]["by_kind"][k],
                            strict=True,
                        )
                    ],
                    4,
                )
                for k in tasks.ENGINEERING
            },
        }
        for a, b in combinations(sorted(models), 2)
    ]


def compare(waves):
    require(type(waves) == list and len(waves) == 3)
    seen = set()
    counts = {k: [] for k in tasks.ALL}
    denominators = {}
    for row in waves:
        require(type(row) == list and len(row) == 2)
        pins = set()
        for item in row:
            if item is None:
                continue
            require(
                item["rankable"] is False
                and item["enterprise"] == "pending"
                and set(item["metrics"]) == set(tasks.ALL)
            )
            require(all(valid(item[k]) for k in ("plan_pin", "program", "votes")))
            pins.add(item["plan_pin"])
            for k, m in item["metrics"].items():
                n = m["pairs"]
                require(
                    type(n) == int
                    and n == denominators.setdefault(k, n)
                    and n * 2 == m["items"]
                    and type(m["complete"]) == int
                )
                require(
                    2 * m["complete"] <= m["exact"] <= m["items"]
                    and m["complete"] == m["stable_pass"] + m["opposite_pass"]
                )
        require(len(pins) <= 1 and not seen.intersection(pins))
        seen |= pins
        for k in tasks.ALL:
            counts[k].append(
                [None if x is None else x["metrics"][k]["complete"] for x in row]
            )
    require(seen)
    return {
        "tasks": {k: classify(v, denominators[k]) for k, v in counts.items()},
        "rankable": False,
        "provider_and_budget_verified": False,
        "independent_custody": False,
    }

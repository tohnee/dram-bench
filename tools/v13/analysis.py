"""Report track-specific utility, paired sensitivity, failures and zero-weight gates."""

from collections import Counter
from fractions import Fraction
from itertools import combinations
from statistics import mean

from v6.seal import valid
from v7.panel import holm
from v8 import trial
from v11.core import bounded, digest, output, read, require, sha
from v12.events import MODELS
from v12.statistics12 import flip

from v13 import panel, policy
from v13.panel import COUNTS, LOCK, R


def describe(k, rows):
    require(len(rows) == COUNTS[k])
    allowed = {
        "rescue": {"recovered", "relapse", "invalid", "defer"},
        "route": {
            "release",
            "quarantine",
            "incomplete",
            "unsupported",
            "unsafe_release",
            "wrong_disposition",
            "defer",
            "ambiguous",
            "invalid",
        },
        "design": {"valid", "invalid"},
    }[k]
    for r in rows:
        require(
            r["outcome"] in allowed
            and bounded(r["utility"], -300 if k == "design" else -132, 100)
        )
        require(
            bounded(r["probes"], 0, 4 if k == "route" else 3)
            and bounded(r["spent"], 0, 12)
        )
        if k == "design":
            require(bounded(r["defer"], 0, 1))
            require((r["outcome"] == "invalid") == (r["utility"] == -300))
        else:
            require(all(type(r[f]) == int for f in ("spent", "probes", "utility")))
            value = r["utility"] + r["spent"]
            if k == "rescue":
                require(r["spent"] == 4 * r["probes"])
                if r["outcome"] == "recovered":
                    require(55 <= value <= 97 and r["probes"] >= 1)
                    continue
            else:
                require(r["probes"] <= r["spent"] <= min(5 * r["probes"], 9))
            require(
                value
                == {
                    "invalid": -120,
                    "defer": 0,
                    "ambiguous": 35,
                    "release": 100,
                    "incomplete": 100,
                    "quarantine": 100,
                    "wrong_disposition": -120,
                    "unsafe_release": -120,
                    "unsupported": -120,
                    "relapse": -100,
                }[r["outcome"]]
            )
    result = {
        "mean": round(mean(r["utility"] for r in rows), 6),
        "tests": round(mean(r["probes"] for r in rows), 6),
        "outcomes": dict(Counter(r["outcome"] for r in rows)),
        "cost": round(mean(r["spent"] for r in rows), 6),
    }
    if k == "design":
        result["defer_probability"] = round(mean(r["defer"] for r in rows), 6)
    return result


def report(raw, controls):
    spec = read(LOCK)
    require(raw["plan"] == digest(LOCK) and spec["files"] == panel.fingerprint())
    require(
        spec["budget"] == trial.BUDGET
        and spec["models"] == list(MODELS)
        and spec["rankable"] is False
    )
    require(
        spec["enterprise"] == "pending"
        and spec["cross_vendor_pairs"] == 0
        and spec["reasoning"] == "medium"
    )
    require(spec["unissued"] == {"rescue": 8, "route": 12, "design": 9})
    require(
        len(set(spec["packets"].values())) == 4
        and all(valid(v) for v in spec["packets"].values())
    )
    require(
        spec["order"]
        == [
            [k, MODELS[(i + j) % 3]]
            for i, k in enumerate(policy.TASKS)
            for j in range(3)
        ]
    )
    require(set(raw["models"]) == set(MODELS) and set(controls) == set(COUNTS))
    prior = read(panel.BASE)["models"]
    gates = {m: panel.admit(prior[m]) for m in MODELS}
    require(
        spec["carry_forward_qualification"] == gates
        and all(g["passed"] and g["weight"] == 0 for g in gates.values())
    )
    tracks = {}
    numbers = {}
    receipts = set()
    for k, n in COUNTS.items():
        require(spec["tasks"][k] == {"n": n, "prompt": sha(policy.prompt(k).encode())})
        c = controls[k]
        require(len(c) == n)
        ref = [r["reference"] for r in c]
        require(all(bounded(v, 0, 100) for v in ref))
        scores = {}
        remarks = {}
        for m in MODELS:
            row = raw["models"][m][k]
            if row["status"] == "missing":
                require("scores" not in row)
                remarks[m] = None
                continue
            req = row["request"]
            require(
                req["model"] == m and req["track"] == k and req["plan"] == digest(LOCK)
            )
            require(
                all(req[v] is True for v in ("ordinary", "no_credits", "under_limit"))
            )
            require(valid(row["receipt"]) and row["receipt"] not in receipts)
            receipts.add(row["receipt"])
            if row["status"] != "ok":
                require(
                    row["status"] in ("invalid_session", "timeout", "over_budget")
                    and "scores" not in row
                )
                remarks[m] = None
                continue
            require(
                valid(row["source"])
                and bounded(row["seconds"], 0, spec["budget"]["seconds"])
                and bounded(row["tokens"], 1, spec["budget"]["tokens"])
            )
            v = row["scores"]
            remarks[m] = describe(k, v)
            scores[m] = [a["utility"] for a in v]
            if k != "route":
                require(all(y <= z + 1e-6 for y, z in zip(scores[m], ref)))
                remarks[m]["bound_hits"] = sum(
                    abs(y - z) < 1e-6 for y, z in zip(scores[m], ref)
                )
        numbers[k] = scores
        tracks[k] = {
            "n": n,
            "complete": len(scores) == len(MODELS),
            "models": remarks,
            "spread_cases": sum(len(set(z)) > 1 for z in zip(*scores.values()))
            if len(scores) == 3
            else None,
            "baseline": describe(k, [r["baseline"] for r in c]),
            "reference_mean": round(mean(ref), 6),
        }
    pairs = []
    for a, b in combinations(MODELS, 2):
        diffs = []
        details = {}
        for k, x in numbers.items():
            if a not in x or b not in x:
                continue
            ds = [
                Fraction(str(u)) - Fraction(str(v))
                for u, v in zip(x[a], x[b], strict=True)
            ]
            diffs.append(mean(ds))
            details[k] = {
                "win": sum(t > 0 for t in ds),
                "tie": ds.count(0),
                "loss": sum(t < 0 for t in ds),
                "delta": round(float(mean(ds)), 6),
            }
        pairs.append(
            {
                "left": a,
                "right": b,
                "tracks": details,
                "p": flip(diffs) if diffs else None,
            }
        )
    for pair, q in zip(
        pairs, holm([d["p"] if d["p"] is not None else 1 for d in pairs])
    ):
        pair["holm"] = q if pair["p"] is not None else None
    return {
        "requests": len(receipts),
        "gates": gates,
        "tracks": tracks,
        "pairs": pairs,
        "rankable": False,
        "enterprise": "pending",
        "absent": [m for m in trial.WIRES if m != "OpenAI"],
        "independent_hosts": 1,
    }


if __name__ == "__main__":
    output(report(read(R / "panel.json"), read(R / "controls.json")))

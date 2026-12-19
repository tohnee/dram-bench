"""Public receipt validation, denominator checks and source-level sensitivity."""

import argparse
import math
from statistics import mean

from v6.seal import valid
from v11.core import bounded, digest, encode, output, read, require, sha

from v14 import inputs, panel, risk
from v14.inputs import R


def needed(limit):
    """Planning only. Independent Bernoulli decisions, 0 observed misses, one-sided 95%."""
    require(0 < limit < 1)
    return math.ceil(math.log(0.05) / math.log1p(-limit))


def totals(c):
    n, b, a, f, h = [c[k] for k in ("n", "bad", "release", "escape", "safe_held")]
    require(all(type(x) == int and x >= 0 for x in [n, b, a, f, h]))
    require(n > 0 and f <= min(b, a) and h == n - b - a + f)
    require(bounded(c["brier"], 0, 1))
    for key, num, den in [
        ("coverage", a, n),
        ("risk_released", f, a),
        ("miss_bad", f, b),
        ("false_hold", h, n - b),
        ("utility", a - 9 * f, n),
    ]:
        require(c[key] == risk.rate(num, den))
    return [n, b, a, f, h]


def validate(v, ref):
    x = totals(v["counts"])
    g = v["by_group"]
    require(g.keys() == ref.keys() and g)
    for k, m in g.items():
        require(
            totals(m)[:2] == [ref[k]["n"], ref[k]["bad"]]
            and bounded(m["risk_half"], 0, 1)
        )
    require(x == list(map(sum, zip(*(totals(t) for t in g.values())))))
    require(
        abs(v["counts"]["brier"] - sum(t["brier"] * t["n"] for t in g.values()) / x[0])
        <= 1.01e-8
    )
    require(
        v["macro"]
        == {
            k: round(mean(t[k] for t in g.values()), 8)
            for k in ("coverage", "utility", "risk_half", "brier")
        }
    )
    return {
        "micro": v["counts"],
        "macro": v["macro"],
        "single_source_brier": [
            min(t["brier"] for t in g.values()),
            max(t["brier"] for t in g.values()),
        ],
    }


def replay(full=False):
    spec = panel.check()
    raw = read(R / "scores.json")
    require(
        raw["plan"] == digest(panel.LOCK) and set(raw["models"]) == set(spec["models"])
    )
    pub = inputs.public() if full else {}
    if full:
        require(inputs.commit(pub) == spec["public_input_commitment"])
    pairs = {m: {} for m in spec["models"]}
    tracks = {}
    for k in risk.TASKS:
        ref = raw["controls"][k]["hold"]["by_group"]
        summary = {}
        for name in ("rule", "neutral", "release", "hold"):
            result = raw["controls"][k][name]
            summary[name] = validate(result, ref)
            if k in pub:
                const = {
                    "neutral": 0.25 if k == "row" else 0.5,
                    "release": 0,
                    "hold": 1,
                }
                pp = [
                    risk.base(k, r["x"])
                    if name == "rule"
                    else [const[name]] * len(r["y"])
                    for r in pub[k]
                ]
                require(result == risk.metrics(k, pub[k], pp))
        require(summary["hold"]["micro"]["release"] == 0)
        require(
            summary["release"]["micro"]["release"]
            == {"traffic": 48, "curve": 140, "row": 14336}[k]
        )
        for m in spec["models"]:
            r = raw["models"][m][k]
            summary[m] = None
            if r["status"] != "ok":
                require("metrics" not in r and "predictions" not in r)
                continue
            req = r["request"]
            require(
                req["ordinary"] is True
                and req["has_credits"] is False
                and req["below_80"] is True
                and req["model"] == m
                and req["task"] == k
                and req["plan"] == raw["plan"]
                and req["start"] > spec["traffic"]["end"]
            )
            require(
                0 < r["tokens"] <= spec["budget"]["tokens"]
                and 0 <= r["seconds"] <= spec["budget"]["seconds"]
            )
            require(all(valid(r[a]) for a in ["source", "receipt", "prediction_hash"]))
            if k == "traffic":
                require("predictions" not in r)
            else:
                pred = r["predictions"]
                require(
                    sha(encode(pred)) == r["prediction_hash"]
                    and len(pred) == spec["public_input_commitment"][k]["n"]
                )
                require(all(risk.valid(a, 32 if k == "row" else 1) for a in pred))
                if full:
                    require(r["metrics"] == risk.metrics(k, pub[k], pred))
            pairs[m][k] = r["metrics"]
            summary[m] = validate(r["metrics"], ref)
        cuts = {}
        if len(ref) > 1:
            for drop in ref:
                cuts[drop] = {
                    m: round(
                        mean(
                            t["brier"]
                            for g, t in scores[k]["by_group"].items()
                            if g != drop
                        ),
                        8,
                    )
                    for m, scores in pairs.items()
                    if k in scores
                }
        tracks[k] = {"scores": summary, "drop_one_brier": cuts}
    return {
        "tracks": tracks,
        "paired": risk.paired(pairs),
        "design_only_required_independent_releases_0_escapes": {
            "1pct": needed(0.01),
            "0.1pct": needed(0.001),
        },
        "eligible_by_prior_name_only": read("results/v13/gates.json")["next_round"],
        "rankable": False,
        "enterprise": "pending",
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--replay", action="store_true")
    output(replay(cli.parse_args().replay))

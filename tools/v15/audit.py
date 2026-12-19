"""Public denominator audit. Private predictions are commitments only."""

from v6.seal import valid
from v11.core import bounded, digest, encode, output, read, require, sha
from v14 import audit as prior

from v15 import maps, pack, panel, risk
from v15.pack import D, R


def verify_score(row, reference):
    small = prior.validate(row, reference)
    for t in row["by_group"].values():
        for v in (25, 50, 75):
            k = t["quota"][str(v)]
            n = t["n"] * v // 100
            require(n > 0 and k["released"] == n and bounded(k["risk"], 0, 1))
            floor = max(0, t["bad"] + n - t["n"]) / n
            require(
                k["minimum_possible_risk"] == round(floor, 8)
                and abs(k["risk"] - k["avoidable_risk"] - floor) < 1.01e-8
            )
        require(t["quota"]["50"]["risk"] == t["risk_half"])
    c = row["counts"]
    require(
        row["costs"]["8"]
        == {"released": c["release"], "escaped": c["escape"], "utility": c["utility"]}
    )
    n, b = c["n"], c["bad"]
    prev = (n, b, n - b)
    for j in (4, 8, 32, 100):
        t = row["costs"][str(j)]
        a, f = t["released"], t["escaped"]
        require(
            type(a) == type(f) == int
            and 0 <= f <= a
            and all(u <= v for u, v in zip([a, f, a - f], prev, strict=True))
        )
        prev = (a, f, a - f)
        require(t["utility"] == round((a - (j + 1) * f) / n, 8))
    return {
        "n": c["n"],
        "unsafe": c["bad"],
        "released": c["release"],
        "escaped": c["escape"],
        "held_safe": c["safe_held"],
        "worst_cost": row["costs"]["100"],
        "macro": small["macro"],
        "brier_range": small["single_source_brier"],
        "risk_avoidable": row["foregone_risk"],
    }


def summarize(full=False):
    spec = panel.check()
    primary = read(R / "scores.json")
    change = read(R / "pairs.json")
    expanded = read(R / "sensitivity.json")
    require(read(D / "sensitivity.json") == maps.spec())
    require(
        primary["plan"] == digest(panel.LOCK)
        and change["plan"] == digest(D / "pairs.json")
    )
    sec = read(D / "pairs.json")
    require(
        sec["primary"] == primary["plan"]
        and sec["script"] == digest(D.parents[1] / "tools/v15/pairs.py")
        and sec["additional_requests"] == 0
    )
    m = primary["models"]
    require(
        sorted(m)
        == sorted(expanded)
        == sorted(change["models"])
        == sorted(panel.MODELS)
    )
    require(risk.paired(m) == primary["paired"])
    ref = {k: s["rule"]["by_group"] for k, s in primary["controls"].items()}
    public = pack.public() if full else {}
    if full:
        require(spec["public_input_commitment"] == pack.commit(public))
        require(primary["field"] == pack.field.cohort(read(pack.field.CACHE))[1])
    controls = {}
    for k, r in primary["controls"].items():
        for key, t in r.items():
            verify_score(t, ref[k])
            if k in public:
                rows = public[k]
                pr = [
                    risk.base(k, x["x"])
                    if key == "rule"
                    else [{"neutral": 0.5, "release": 0, "hold": 1}[key]]
                    for x in rows
                ]
                require(t == risk.metrics(k, rows, pr))
        controls[k] = verify_score(r["rule"], ref[k])
    out = {}
    done = 0
    for name in panel.MODELS:
        obs = {}
        for k in risk.TASKS:
            row = m[name][k]
            r = row["request"]
            require(
                r["plan"] == primary["plan"]
                and r["model"] == name
                and r["task"] == k
                and r["ordinary"] is r["below_80"] is True
                and r["has_credits"] is False
            )
            require(
                valid(row["receipt"])
                and valid(row["source"])
                and bounded(row["seconds"], 0, 240)
                and 0 < row["tokens"] <= 64000
            )
            require(
                row["status"] in ("ok", "invalid_prediction")
                and ("predictions" not in row and "text" not in row)
            )
            if row["status"] == "ok":
                require(valid(row["prediction_hash"]))
                obs[k] = verify_score(row["metrics"], ref[k])
                done += 1
            else:
                require("metrics" not in row)
                obs[k] = None
        p = change["models"][name]
        require(p["source"] == m[name]["rtl"]["source"] and p["status"] == "ok")
        obs["pairs"] = p["scores"]
        verify_score(p["diagnostic"], p["diagnostic"]["by_group"])
        for t in p["scores"].values():
            require(
                t["changed"] + t["controls"] == 36
                and 0 <= t["both_actions_correct"] <= t["rank_strict"] <= t["changed"]
            )
            require(
                0 <= t["controls_both_correct"] <= t["controls"]
                and t["unsafe_released"] <= t["changed"] - t["both_actions_correct"]
            )
        obs["map_diagnostic"] = {}
        for budget, t in expanded[name].items():
            require(budget in ("50", "250") and sum(t["outcomes"].values()) == 288)
            brief = {"outcomes": t["outcomes"]}
            if t["outcomes"].get("valid") == 288:
                require(len(t["predictions"]) == 288)
                brief["scores"] = verify_score(t["metrics"], ref["maps"])
                if full:
                    require(
                        t["metrics"]
                        == risk.metrics("maps", public["maps"], t["predictions"])
                    )
            else:
                require("metrics" not in t)
            obs["map_diagnostic"][budget] = brief
        out[name] = obs
    gates = {
        g: (
            "admission"
            if all(
                t["pairs"][g]["both_actions_correct"] == t["pairs"][g]["changed"]
                and t["pairs"][g]["controls_both_correct"] == t["pairs"][g]["controls"]
                for t in out.values()
            )
            else "diagnostic"
        )
        for g in pack.rig.GROUPS
    }
    return {
        "models": out,
        "baseline": controls,
        "pair_policy_next_round": gates,
        "calls": len(spec["order"]),
        "valid_primary": done,
        "rankable": False,
        "paired": primary["paired"],
        "reserve": spec["unissued"],
        "enterprise": "pending",
        "per_die_lots": dict.fromkeys(["DDR5", "HBM3", "HBM4"]),
        "exposure_verified": False,
        "jedec_fraction": None,
        "ordinary_subscription_only": True,
        "paid_fallback": False,
        "plan": sha(encode(spec)),
    }


if __name__ == "__main__":
    import sys

    output(summarize("--full" in sys.argv))

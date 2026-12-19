"""Die exposure and false-release bounds. Restrict to independently held-out products."""

import argparse
from collections import defaultdict

from v6.seal import private, valid
from v7.custody import evidence
from v10.custody import canonical
from v11.core import digest, encode, output, read, require
from v12.field import FAMILIES, aggregate
from v13.lineage import inspect

from v14.risk import rate


def bounds(pairs):
    """One irreversible disposition per die. None = follow-up incomplete with no observed UE."""
    require(
        pairs
        and all(type(a) == bool and (y is None or type(y) == bool) for a, y in pairs)
    )
    n = len(pairs)
    r = sum(a for a, y in pairs)
    ue = sum(y is True for a, y in pairs)
    misses = sum(a and y is True for a, y in pairs)
    unknown = sum(y is None and a for a, y in pairs)
    held = sum(y is None and not a for a, y in pairs)
    return {
        "n": n,
        "released": r,
        "confirmed_UE": ue,
        "confirmed_escapes": misses,
        "unknown_released": unknown,
        "unknown_held": held,
        "risk_identification_interval": [rate(misses, r), rate(misses + unknown, r)],
        "escape_fraction_all_UE": [
            rate(misses, ue + held) if ue + held else (1 if unknown else None),
            rate(misses + unknown, ue + unknown)
            if ue + unknown
            else (0 if held else None),
        ],
    }


def evaluate(x, plan):
    aggregate(x["roster"], x["events"], x["cutoff_hour"])
    require(
        plan["scope"] == "prospective-UE"
        and plan["unexposed"] is True
        and plan["roster_frozen"] is True
    )
    horizon = plan["horizon_hours"]
    require(type(horizon) == int and horizon > 0)
    test = {}
    family = {}
    development = set()
    for row in x["roster"]:
        f = row["family"]
        for k in ("part", "design", "carrier", "site", "lot", "die"):
            require(family.setdefault((k, canonical(row[k])), f) == f)
        if row["split"] == "test":
            test[canonical(row["die"])] = row
        else:
            development.add(f)
    require(development and development.isdisjoint(r["family"] for r in test.values()))
    require(development | {r["family"] for r in test.values()} == set(FAMILIES))
    failures = defaultdict(set)
    for e in x["events"]:
        if e["severity"] == "UE":
            failures[canonical(e["die"])].add(e["hour"])
    groups = defaultdict(list)
    carriers = defaultdict(set)
    for d in plan["decisions"]:
        key = canonical(d["die"])
        require(key in test)
        r = test.pop(key)
        t = d["decision_hour"]
        require(
            type(t) == type(d["feature_end_hour"]) == int and type(d["release"]) == bool
        )
        require(r["start_hour"] <= d["feature_end_hour"] <= t < r["stop_hour"])
        require(not any(u <= t for u in failures[key]))
        positive = any(u <= t + horizon for u in failures[key])
        # Exposure intervals are right-open. Complete follow-up includes the terminal hour.
        outcome = positive if positive or r["stop_hour"] > t + horizon else None
        groups[r["family"]].append((d["release"], outcome))
        carriers[r["family"]].add(canonical(r["carrier"]))
    require(not test)
    return {
        "products": {
            g: bounds(v) | {"carriers": len(carriers[g])} for g, v in groups.items()
        },
        "enterprise": "pending",
        "rankable": False,
        "independence_verified": False,
    }


def audit(directory, field_pin, decision_pin):
    root = private(directory)
    inspect(root, field_pin)
    f = root / "field.json"
    p = root / "release.json"
    require(
        valid(decision_pin)
        and p.resolve().is_relative_to(root)
        and digest(p) == decision_pin
        and digest(f) == field_pin
    )
    x = read(f)
    plan = read(p)
    require(plan["field_sha256"] == field_pin)
    seen = (
        {e["closure_digest"] for e in x["events"]}
        | {e["trace"]["sha256"] for e in x["events"]}
        | {r["mapping"]["sha256"] for r in x["roster"]}
        | {x[k]["sha256"] for k in ("rights", "roster_evidence", "adjudication")}
    )
    for ref in [plan["precommit"], plan["review"]] + [
        v["snapshot"] for v in plan["decisions"]
    ]:
        pin = evidence(root, ref)
        require(pin not in seen)
        seen.add(pin)
    # Bind the decision projection to a separate custody record, without post-outcome identifiers.
    expected = {k: plan[k] for k in ("scope", "horizon_hours", "decisions")}
    require(encode(read(root / plan["precommit"]["file"])) == encode(expected))
    for d in plan["decisions"]:
        snap = read(root / d["snapshot"]["file"])
        require(
            canonical(snap["die"]) == canonical(d["die"])
            and type(snap["as_of_hour"]) == int
            and snap["as_of_hour"] == d["feature_end_hour"]
        )
        require(
            set(snap) == {"die", "as_of_hour", "features"}
            and type(snap["features"]) == list
            and snap["features"]
            and all(
                type(t) in (int, float) and -1e100 < t < 1e100 for t in snap["features"]
            )
        )
    result = evaluate(x, plan)
    require(digest(p) == decision_pin and digest(f) == field_pin)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ["directory", "field_pin", "decision_pin"]:
        cli.add_argument(name)
    output(audit(**vars(cli.parse_args())))

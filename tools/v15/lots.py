"""Held-out field lots and optional blind linkage to manufacturing tickets. Local use only."""

from collections import defaultdict

from v6.seal import digest as pin_object
from v6.seal import private, valid
from v7.custody import evidence
from v10.custody import audit as audit_tickets
from v10.custody import canonical
from v11.core import digest, encode, output, read, require
from v12.field import FAMILIES
from v14 import cohort


def evaluate(x, plan):
    base = cohort.evaluate(x, plan)
    test = {canonical(r["die"]): r for r in x["roster"] if r["split"] == "test"}
    blocks = defaultdict(lambda: defaultdict(list))
    owners = {}
    ue = defaultdict(set)
    for event in x["events"]:
        if event["severity"] == "UE":
            ue[canonical(event["die"])].add(event["hour"])
    for d in plan["decisions"]:
        ident = canonical(d["die"])
        r = test.pop(ident)
        family = r["family"]
        lot = canonical(r["lot"])
        for k in ("site", "carrier"):
            tok = (k, canonical(r[k]))
            require(owners.setdefault(tok, lot) == lot)
        stop = d["decision_hour"] + plan["horizon_hours"]
        label = (
            True
            if any(t <= stop for t in ue[ident])
            else (False if r["stop_hour"] > stop else None)
        )
        blocks[family][lot].append((d["release"], label))
    require(not test)
    groups = {}
    for family, lots in blocks.items():
        require(len(lots) >= 2)
        rows = []
        for key, batch in lots.items():
            left = [pair for k, v in lots.items() if k != key for pair in v]
            rows.append(
                {"lot": cohort.bounds(batch), "without_lot": cohort.bounds(left)}
            )
        rows.sort(key=encode)
        risks = [t["lot"]["risk_identification_interval"][1] for t in rows]
        defined = [t for t in risks if t is not None]
        # The highest upper bound is only defined for a policy that released in every lot.
        groups[family] = {
            "lots": rows,
            "no_release_lots": risks.count(None),
            "worst_upper_if_all_release": max(defined)
            if len(defined) == len(rows)
            else None,
        }
    return {**base, "lot_sensitivity": groups, "sample_size_is_not_independent": True}


def inputs(root, field_pin, decision_pin):
    path = private(root)
    cohort.audit(path, field_pin, decision_pin)
    f, p = path / "field.json", path / "release.json"
    x, plan = read(f), read(p)
    require(
        digest(f) == field_pin
        and digest(p) == decision_pin
        and pin_object(x) == pin_object(read(f))
        and pin_object(plan) == pin_object(read(p))
    )
    return x, plan


def audit(root, field_pin, decision_pin):
    return evaluate(*inputs(root, field_pin, decision_pin))


def link(root, x, plan, t, pin):
    # Assess ticket truth A/B separately from UE. Tested field units are not a full CP/FT yield denominator.
    audit_tickets(t, pin)
    require(t["cutoff"] == x["cutoff_hour"] and t["trained_through"] < t["cutoff"])
    require(t["clock"] == "shared-hours" and t["rights_confirmed"] is True)
    seen = set()

    def check(ref):
        h = evidence(root, ref)
        require(h not in seen)
        seen.add(h)

    check(t["rights"])
    check(t["protocol"])
    decisions = {canonical(d["die"]): d for d in plan["decisions"]}
    units = {canonical(r["die"]): r for r in x["roster"]}
    enrolled = set()
    groups = defaultdict(list)
    for r in t["events"]:
        for ref in ("ticket", "closure", "linkage"):
            check(r[ref])
        join = read(root / r["linkage"]["file"])
        key = canonical(join["die"])
        require(key not in enrolled)
        enrolled.add(key)
        unit = units[key]
        require(canonical(join["parent_incident"]) == canonical(r["parent_incident"]))
        require(canonical(join["wafer"]) == canonical(r["lineage"]["wafer"]))
        require(unit["split"] == r["split"] and unit["family"] == r["product_family"])
        require(
            all(
                canonical(unit[k]) == canonical(r["lineage"][k])
                for k in ["lot", "design"]
            )
        )
        require(
            type(r["critical"]) == bool
            and r["truth"] in ("A", "B")
            and (not r["critical"] or r["truth"] == "B")
        )
        require(all(type(r[k]) == int for k in ("latest_input", "as_of", "resolved")))
        require(r["as_of"] <= unit["start_hour"] and r["resolved"] <= x["as_of_hour"])
        require(
            type(r["observations"]) == list
            and all(
                type(z) in (int, float) and -1e100 < z < 1e100
                for z in r["observations"]
            )
        )
        if key in decisions:
            d = decisions[key]
            require(r["resolved"] > d["decision_hour"])
            snapshot = read(root / d["snapshot"]["file"])
            require(encode(snapshot["features"]) == encode(r["observations"]))
            groups[unit["family"] + "/" + r["step"]].append(
                (d["release"], r["truth"] == "B", r["critical"])
            )
    require(decisions.keys() <= enrolled)
    return {
        k: {
            "decisions": len(v),
            "released": sum(a for a, b, c in v),
            "bad": sum(b for a, b, c in v),
            "escaped": sum(a and b for a, b, c in v),
            "critical": sum(c for a, b, c in v),
            "critical_escaped": sum(a and c for a, b, c in v),
        }
        for k, v in groups.items()
    }


def linked(root, field_pin, decision_pin, ticket_pin):
    root = private(root)
    path = root / "tickets.json"
    require(
        valid(ticket_pin)
        and path.resolve().is_relative_to(root)
        and digest(path) == ticket_pin
    )
    x, plan = inputs(root, field_pin, decision_pin)
    t = read(path)
    summary = link(root, x, plan, t, pin_object(t))
    require(digest(path) == ticket_pin)
    return {**evaluate(x, plan), "tickets": summary, "physical_yield": None}


def rotations(sources):
    # Three separate data cuts. No subject or wafer lots reused, even across rotations.
    seen = set()
    out = {}
    for x, p in sources:
        test = {r["family"] for r in x["roster"] if r["split"] == "test"}
        require(len(test) == 1)
        target = test.pop()
        require(target not in out)
        lineage = {
            (k, canonical(r[k]))
            for k in ["die", "carrier", "lot", "site", "part", "design"]
            for r in x["roster"]
        }
        lineage.update(("closure", e["closure_digest"]) for e in x["events"])
        require(seen.isdisjoint(lineage))
        seen.update(lineage)
        out[target] = evaluate(x, p)
    require(set(out) == set(FAMILIES))
    return {"cuts": out, "rankable": False, "enterprise": "pending"}


if __name__ == "__main__":
    import sys

    args = sys.argv[1:]
    if len(args) == 9:
        output(rotations([inputs(*args[j : j + 3]) for j in (0, 3, 6)]))
    elif len(args) == 4:
        output(linked(*args))
    else:
        output(audit(*args))

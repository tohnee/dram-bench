"""Optional private field-event audit. Only die-level exposure and adjudicated incidents."""

import argparse
from collections import defaultdict

from v6.seal import private, valid
from v7.custody import evidence
from v10.custody import canonical
from v11.core import digest, output, read, require

FAMILIES = ("DDR5", "HBM3", "HBM4")
KEYS = ("die", "lot", "part", "design", "site")


def aggregate(roster, events, cutoff):
    """Count field incidents per die-hour. Multiple alerts must share the same incident."""
    require(
        type(cutoff) == int
        and cutoff > 0
        and type(roster) == list
        and roster
        and type(events) == list
    )
    units = {}
    seen = {}
    lineage = defaultdict(set)
    raw = defaultdict(list)
    for row in roster:
        require(
            row["family"] in FAMILIES
            and row["unit"] == "die"
            and row["mode"] == "field"
        )
        a, b = row["start_hour"], row["stop_hour"]
        require(type(a) == type(b) == int and 0 <= a < b)
        side = row["split"]
        require((side == "dev" and b <= cutoff) or (side == "test" and a >= cutoff))
        d = canonical(row["die"])
        require(d not in units)
        units[d] = row
        lineage[side].update((k, canonical(row[k])) for k in KEYS)
        raw[side, row["family"]].append(b - a)
    require(
        lineage["dev"]
        and lineage["test"]
        and lineage["dev"].isdisjoint(lineage["test"])
    )
    alerts = set()
    for r in events:
        d = canonical(r["die"])
        require(d in units)
        u = units[d]
        key = canonical(r["incident"])
        alert = canonical(r["alert"])
        require(
            alert not in alerts and r["injected"] is False and r["exposed"] is False
        )
        alerts.add(alert)
        t = r["hour"]
        c = r["closed_hour"]
        require(
            type(t) == type(c) == int
            and u["start_hour"] <= t < u["stop_hour"]
            and t < c
        )
        require(u["split"] == "test" or c < cutoff)
        require(r["severity"] in ("CE", "UE") and valid(r["closure_digest"]))
        val = d, r["severity"], r["closure_digest"], c
        require(seen.setdefault(key, val) == val)
    require(len({row[2] for row in seen.values()}) == len(seen))
    out = {}
    for (side, fam), hours in sorted(raw.items()):
        hits = [
            (d, s)
            for d, s, _, _ in seen.values()
            if units[d]["split"] == side and units[d]["family"] == fam
        ]
        out[side + "/" + fam] = {
            "dies": len(hours),
            "die_hours": sum(hours),
            "incidents": len(hits),
            "affected": len({d for d, s in hits}),
            "ue": sum(s == "UE" for d, s in hits),
            "incident_rate_per_billion_die_hours": 1e9 * len(hits) / sum(hours),
        }
    return {
        "audit": out,
        "alerts": len(alerts),
        "duplicates_collapsed": len(alerts) - len(seen),
        "enterprise": "pending",
        "rankable": False,
    }


def audit(directory, pin):
    root = private(directory)
    require(root.is_dir())
    plan = root / "field.json"
    require(valid(pin) and digest(plan) == pin and plan.resolve().is_relative_to(root))
    item = read(plan)
    require(item["scope"] == "field-audit" and item["roster_complete"] is True)
    refs = {
        evidence(root, item[k]) for k in ("rights", "roster_evidence", "adjudication")
    }
    require(len(refs) == 3)
    for e in item["events"]:
        require(
            evidence(root, e["closure"]) == e["closure_digest"]
            and e["closure_digest"] not in refs
        )
    return aggregate(item["roster"], item["events"], item["cutoff_hour"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory")
    cli.add_argument("pin")
    args = cli.parse_args()
    output(audit(args.directory, args.pin))

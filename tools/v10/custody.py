"""Stricter enrollment for an authorized, prospective product transfer. No operational approvals."""

import sys
import unicodedata

from v6.seal import digest, private, valid
from v7 import custody

from v10.core import output, read, require


def canonical(v):
    require(type(v) == str)
    value = unicodedata.normalize("NFKC", v).strip().casefold()
    require(
        value
        and value
        not in ("na", "n/a", "unknown", "pending", "null", "-", "未知", "待核")
    )
    return value


def audit(plan, pin):
    require(valid(pin) and digest(plan) == pin)
    require(plan["scope"] == "internal-review" and plan["events"])
    groups = {"dev": set(), "test": set()}
    seen = set()
    for e in plan["events"]:
        require(
            e["origin"] == "ticket"
            and e["step"] in ("CP", "FT")
            and e["exposed"] is False
        )
        require(
            e["split"] in groups and e["latest_input"] <= e["as_of"] < e["resolved"]
        )
        require(
            e["split"] == "test"
            and e["as_of"] >= plan["cutoff"]
            or e["split"] == "dev"
            and e["resolved"] < plan["cutoff"]
        )
        incident = canonical(e["parent_incident"])
        # Combine re-tests, sublots and re-openings before enrollment.
        require(incident not in seen)
        seen.add(incident)
        fields = {
            k: e[k] for k in ("product_family", "mask_revision", "test_program_family")
        }
        require(set(e["lineage"]) == {"design", "cause", "lot", "wafer", "tool"})
        groups[e["split"]].update(
            (k, canonical(z)) for k, z in {**fields, **e["lineage"]}.items()
        )
        require(e["observations"] and len(e["observations"]) == len(e["available_at"]))
        require(
            all(type(t) == int and t <= e["latest_input"] for t in e["available_at"])
        )
    require(all(groups.values()) and not groups["test"] & groups["dev"])


def freeze(args):
    directory, pin, key, dest = args
    source = private(directory)
    plan = read(source / "plan.json")
    audit(plan, pin)
    # The original custody layer checks the same digest again before sealing and writing.
    return custody.main(["freeze", directory, pin, key, dest])


if __name__ == "__main__":
    output(freeze(sys.argv[1:]))

"""Intranet only. Match four signed arms before releasing any denominator."""

from collections import defaultdict

from v6.seal import private
from v11.core import output, require
from v16 import field_control as ctl
from v17 import cohort
from v18 import arms


def status():
    return {
        **arms.status(),
        "denominators": dict.fromkeys(cohort.FAMILIES),
        "tail": None,
    }


def audit(directory, ledger, protocol, decision, bundle, adjudication, qa, fa):
    root = private(directory)
    sealed = (root, ledger, protocol, decision, bundle)
    result = arms.audit(*sealed, adjudication, qa, fa)
    frozen, _, _, votes, _ = arms.compare_locked(*sealed)
    ev, book, lock, _, plan, graph, units, current, modes, parents, *_ = frozen
    ev.phase = "outcome"
    outcomes = ev.pinned("adjudication.json", adjudication)
    ends, incomplete, tickets = ctl.followup(ev, plan, outcomes, units)
    bad, unknown, *_ = ctl.incidents(
        ev, plan, outcomes, units, ends, graph, parents, tickets
    )
    target = plan["decision_hour"] + plan["horizon_hours"]
    labels = {
        d: True
        if d in bad
        else None
        if d in unknown or d in incomplete or ends[d] <= target
        else False
        for d in current
    }
    # All scheduled product cuts x four arms x two risk endpoints x two populations.
    tail = 0.05 / (
        sum(len(s["products"]) for s in book["slots"]) * len(arms.ROLES) * 2 * 2
    )

    def summarize(members):
        risks = {}
        for arm in arms.ROLES:
            groups = defaultdict(list)
            for d in members:
                groups[graph.group(d)].append((votes[arm][d], labels[d]))
            risks[arm] = cohort.risk(groups, lock, tail)
        return {
            "at_risk": len(members),
            "lots": len({units[d]["lot"] for d in members}),
            "lineages": len({graph.group(d) for d in members}),
            "confirmed_failures": sum(labels[d] is True for d in members),
            "valid_negatives": sum(labels[d] is False for d in members),
            "unknown": sum(labels[d] is None for d in members),
            "by_arm": risks,
        }

    table = dict.fromkeys(cohort.FAMILIES)
    for product, p in result["products"].items():
        members = {d for d in current if units[d]["family"] == product}
        t = summarize(members)
        t["first_risk"] = summarize({d for d in members if modes[d] == "first_risk"})
        t["recurrence"] = sum(modes[d] == "recurrence" for d in members)
        t["history_unknown"] = sum(modes[d] == "history_unknown" for d in members)
        for arm, row in p["arms"].items():
            counts = row["dies"]
            require(
                counts["n"] == t["at_risk"]
                and counts["failed_dies"] == t["confirmed_failures"]
                and counts["unknown_held"] + counts["unknown_released"] == t["unknown"]
            )
            require(
                row["components"]["missed"]
                == t["by_arm"][arm]["miss_given_failed_component"]["observed"][0]
            )
        table[product] = t
    return {
        **result,
        "denominators": table,
        "tail": tail,
        "interpretation": "Bonferroni one-sided iid component sensitivity only; no inference of independence, no production clearance.",
    }


if __name__ == "__main__":
    import sys

    output(audit(*sys.argv[1:]) if len(sys.argv) > 1 else status())

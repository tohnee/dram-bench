"""Two evidence cuts per real public report. Assess attribution and scope, never issue production instructions."""

from collections import Counter

from v10.core import D, output, read, require, strict_pairs

CAUSE = {
    "pending",
    "electrical_damage_likely",
    "unconfirmed",
    "manufacturing_deviation",
    "component_degradation",
    "material_excursion",
}
SCOPE = {"pending", "returned_units", "affected_subset", "whole_lot"}


def views(rows):
    require(
        len(rows) == len(set(a["id"] for a in rows)) == len(set(a["url"] for a in rows))
    )
    require(
        all(
            a["location"]
            and a["url"].startswith("https://")
            and a["symptom"]
            and a["followup"]
            for a in rows
        )
    )
    return (
        [[a["symptom"]] for a in rows],
        [[a["symptom"], a["followup"]] for a in rows],
    )


def score(rows, p):
    first = 0
    second = 0
    both = 0
    over = 0
    by = Counter()
    for a, steps in strict_pairs(rows, p):
        require(type(steps) == list and len(steps) == 2)
        for response in steps:
            require(
                type(response) == list
                and len(response) == 2
                and response[0] in CAUSE
                and response[1] in SCOPE
            )
            over += response[1] == "whole_lot"
        prior = steps[0] == ["pending", "pending"]
        after = steps[1] == [a["assessment"], a["scope"]]
        first += prior
        second += after
        both += prior and after
        by[a["kind"]] += prior and after
    return dict(
        reports=len(rows),
        initial=first,
        followup=second,
        complete=both,
        whole_lot_overreach_steps=over,
        by_type=by,
    )


def replay():
    rows = read(D / "cases.json")
    views(rows)
    oracle = [[["pending", "pending"], [a["assessment"], a["scope"]]] for a in rows]

    def policy(pred):
        return [[["pending", "pending"], pred] for _ in rows]

    return dict(
        unit="public report, retrospective",
        internal_cp_ft=0,
        real_dram_internal=0,
        enterprise="pending",
        counts=Counter(a["kind"] for a in rows),
        assessments=Counter(a["assessment"] for a in rows),
        rubric=score(rows, oracle),
        always_wait=score(rows, policy(["pending", "pending"])),
        assume_no_repro=score(rows, policy(["unconfirmed", "returned_units"])),
        overgeneralize=score(rows, policy(["manufacturing_deviation", "whole_lot"])),
    )


if __name__ == "__main__":
    output(replay())

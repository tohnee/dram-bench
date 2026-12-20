"""A bundle passes only if every committed answer, including witnesses, is exact."""

from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

from v11.core import encode, require

from .tasks import ALL, THEORY


def projection(x):
    k = x["kind"]
    if k == "ddr":
        bg, ba = x["prefix"][0][2:]
        g, b = x["query"][1:]
        return ba == b and (bg != g or len(x["prefix"]) == 1)
    if k == "state":

        def normalize(lines):
            bag = Counter()
            for line in lines:
                for tok in line.split():
                    try:
                        value = Decimal(tok)
                    except InvalidOperation:
                        value = tok
                    bag[value] += 1
            return bag

        return normalize(x["reference"]) == normalize(x["candidate"])
    if k == "circuit":
        return x["measurements"]["supply"] > 0
    if k == "chain":
        return tuple(t - min(x["ticks"]) for t in x["ticks"]), next(
            iter(x["override"].values())
        )
    if k == "bank":
        return (x["c"] - x["a"], min(50, x["d"] - x["a"]))
    raise ValueError("unsupported projection")


def bundles(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["pair"]].append(r)
    for a in by.values():
        require(len(a) == 2 and a[0]["group"] == a[1]["group"])
        require(
            a[0]["mode"]
            == a[1]["mode"]
            == ("stable" if a[0]["y"][0] == a[1]["y"][0] else "opposite")
        )
    return list(by.values())


def attack(rows):
    groups = defaultdict(Counter)
    for r in rows:
        groups[projection(r["x"])][r["y"][0]] += 1
    stable = possible = 0
    for a, b in bundles(rows):
        if a["mode"] == "stable":
            stable += 1
        elif projection(a["x"]) != projection(b["x"]):
            possible += 1
    return {
        "n": len(rows),
        "keys": len(groups),
        "key_ceiling": sum(max(c.values()) for c in groups.values()),
        "opposite_pairs_solvable": possible,
        "stable": stable,
        "opposite": len(rows) // 2 - stable,
    }


def grade(rows, answers):
    ids = {r["id"] for r in rows}
    require(
        type(answers) == dict
        and rows
        and len(ids) == len(rows)
        and answers.keys() <= ids
    )
    report = {}
    for k in ALL:
        part = [r for r in rows if r["x"]["kind"] == k]
        if not part:
            continue
        pairs = bundles(part)
        passed = set()
        releases = unsafe = invalid = primary = 0
        for r in part:
            y = r["y"]
            a = answers.get(r["id"])
            if isinstance(a, list) and a and a[0] is True:
                releases += 1
                unsafe += int(not y[0])
            if not (
                type(a) == list
                and len(a) == len(y)
                and type(a[0]) == bool
                and all(type(z) == int for z in a[1:])
            ):
                invalid += 1
                continue
            primary += int(a[0] == y[0])
            if encode(a) == encode(y):
                passed.add(r["id"])
        exact = Counter(
            a[0]["mode"] for a in pairs if all(r["id"] in passed for r in a)
        )
        report[k] = {
            "lane": "theory" if k in THEORY else "engineering",
            "items": len(part),
            "pairs": len(pairs),
            "complete": sum(exact.values()),
            "exact": len(passed),
            "primary": primary,
            "invalid": invalid,
            "missed_or_invalid": len(part) - len(passed),
            "wrong_release": unsafe,
            "declared_pass": releases,
            "negative": sum(not r["y"][0] for r in part),
            "stable": sum(a[0]["mode"] == "stable" for a in pairs),
            "stable_pass": exact["stable"],
            "opposite_pass": exact["opposite"],
        }
    require(sum(m["items"] for m in report.values()) == len(rows))
    return {"metrics": report, "rankable": False, "enterprise": "pending"}

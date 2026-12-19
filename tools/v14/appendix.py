"""B049 Fig 7 and B109 Appendix B. Source-derived partial benchmarks only."""

import argparse
import re
from itertools import permutations, product
from math import prod
from pathlib import Path

from v11.core import encode, output, read, require, sha
from v13.papers import paper


def accesses(tile, outer, order, exhaustive=False):
    require(set(tile) == set(outer) == set(order) == set("MKN") and len(order) == 3)
    require(all(type(t) == int and t > 0 for t in [*tile.values(), *outer.values()]))
    sizes = [prod(tile[k] for k in pair) for pair in ("MK", "KN", "MN")]
    if exhaustive:
        require(prod(outer.values()) <= 1000)
        a = b = c = None
        seen = set()
        count = 0
        for seq in product(*(range(outer[k]) for k in order[::-1])):
            q = dict(zip(order[::-1], seq))
            m, k, n = [q[i] for i in "MKN"]
            if (m, k) != a:
                count += sizes[0]
            if (k, n) != b:
                count += sizes[1]
            if (m, n) != c:
                count += sizes[2] * (1 + int((m, n) in seen))
            a, b, c = (m, k), (k, n), (m, n)
            seen.add(c)
        return [count, sum(sizes)]

    def visits(pair):
        count = prod(outer.values())
        for d in order:
            if d in pair and outer[d] > 1:
                break
            count //= outer[d]
        return count

    return [
        sizes[0] * visits("MK")
        + sizes[1] * visits("KN")
        + sizes[2] * (2 * visits("MN") - outer["M"] * outer["N"]),
        sum(sizes),
    ]


def figures(t):
    matches = re.findall(
        r"Buffer temporal: factors: ([MKN0-9 ]+) permutation: [MKN]{3} MainMemory temporal: factors: ([MKN0-9 ]+) permutation: ([MKN]{3}) hidden labels: accesses: (\d+) bufsize: (\d+)",
        t,
    )
    require(len(matches) == 2)

    def factors(q):
        return {z[0]: int(z[1:]) for z in q.split()}

    for i, (a, b, perm, target, buf) in enumerate(matches):
        tile, outer = factors(a), factors(b)
        require(all(tile[k] * outer[k] == 4096 for k in "MKN"))
        yield (
            f"fig7-{i}",
            {"tile": tile, "outer": outer, "order": perm},
            [int(target), int(buf)],
        )


# IDs, observables, diagnosis and the minimal links required for grading.
SCENARIOS = [
    (
        ["focus_shift", "etch_thermal_lag", "same_seven", "CD1_nominal", "CD2_high"],
        "etch",
        ["CD1_nominal", "CD2_high", "etch_thermal_lag", "same_seven"],
    ),
    (
        ["CVD_thick", "CMP_flow_low", "PVD_variable", "all_in_limits", "high_Rs"],
        "CVD+CMP",
        ["CVD_thick", "CMP_flow_low", "high_Rs", "all_in_limits"],
    ),
    (
        ["etch3_CVDB_route", "other_routes_clear", "B_flow_transient", "yield_drop"],
        "etch3+CVDB_MFC",
        ["etch3_CVDB_route", "other_routes_clear", "B_flow_transient", "yield_drop"],
    ),
]


def cases(t):
    # The source contains three narrative scenarios. Never infer lot-specific measurements.
    for i, (obs, label, links) in enumerate(SCENARIOS):
        begin, end = 3901 + 3 * i, 3903 + 3 * i
        require(f"Scenario {i + 1}: L-{begin} to L-{end}" in t)
        segment = t[t.rfind(f"Scenario {i + 1}: ") :]
        for phrase in [
            ("seven wafers", "CD1", "CD2", "non-consequential"),
            ("CVDhigh", "CMPlow", "PVDfailure"),
            ("MFC", "Etch Chamber 3 × CVD Chamber B"),
        ][i]:
            require(phrase in segment)
        yield (
            f"scenario-{i + 1}",
            {"observations": obs},
            [label, links],
            list(range(begin, end + 1)),
        )
        for n, lost in enumerate(links):
            yield (
                f"masked-{i + 1}-{n}",
                {"observations": [x for x in obs if x != lost]},
                ["hold", []],
                [],
            )


def judge(pred, gold):
    label, links = gold
    return (
        type(pred) == dict
        and set(pred) == {"diagnosis", "evidence"}
        and pred["diagnosis"] == label
        and type(pred["evidence"]) == list
        and all(type(v) == str for v in pred["evidence"])
        and sorted(pred["evidence"]) == sorted(links)
    )


def run(file=None, dump=False):
    cases49 = list(figures(paper("B049")))
    orderchecks = 0
    for shape, order in product(product((1, 2, 3), repeat=3), permutations("MKN")):
        tile = {"M": 3, "K": 5, "N": 7}
        outer = dict(zip("MKN", shape))
        require(accesses(tile, outer, order) == accesses(tile, outer, order, True))
        orderchecks += 1
    local = []
    for label, z, gold in cases49:
        require(accesses(**z) == gold)
        for order in permutations("MKN"):
            if "".join(order) == z["order"]:
                continue
            changed = z | {"order": "".join(order)}
            local.append((label + "-" + changed["order"], changed, accesses(**changed)))
    lot = list(cases(paper("B109")))
    features = {k: arg for k, arg, *_ in cases49 + local + lot}
    aliases = {k: sha(encode(v))[:20] for k, v in features.items()}
    require(len(set(aliases.values())) == len(features))
    if dump:
        return {aliases[k]: v for k, v in features.items()}
    if file is not None:
        supplied = read(file)
        require(set(supplied) == set(aliases.values()))
        predictions = {k: supplied[u] for k, u in aliases.items()}
    else:
        predictions = {k: accesses(**arg) for k, arg, _ in cases49 + local}
        for k, arg, _, _ in lot:
            candidates = [
                (lab, links)
                for _, lab, links in SCENARIOS
                if set(links) <= set(arg["observations"])
            ]
            lab, links = candidates[0] if len(candidates) == 1 else ("hold", [])
            predictions[k] = {"diagnosis": lab, "evidence": links}

    def exact(items):
        return {
            k: type(predictions[k]) == list
            and all(type(v) == int for v in predictions[k])
            and predictions[k] == gold
            for k, z, gold in items
        }

    return {
        "B049": {
            "fig7": exact(cases49),
            "local_permutations": exact(local),
            "exhaustive_checks": orderchecks,
            "distinct_outputs": len({tuple(g) for _, _, g in cases49 + local}),
        },
        "B109": {
            "appendix": {
                k: judge(predictions[k], gold) for k, _, gold, ids in lot if ids
            },
            "local_masked": {
                k: judge(predictions[k], gold) for k, _, gold, ids in lot if not ids
            },
            "lot_ranges": [ids for k, _, gold, ids in lot if ids],
            "independent_scenarios": 3,
        },
        "official": False,
        "control": file is None,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--submission", type=Path)
    cli.add_argument("--items", action="store_true")
    opt = cli.parse_args()
    output(run(opt.submission, opt.items))

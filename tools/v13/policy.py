"""Three diagnostic endpoints. Scores are native utilities, never averaged across tracks."""

from functools import lru_cache
from statistics import median

from v11.core import require
from v12.events import HEADER

PROMPTS = {
    "rescue": """An unseen host has measured a random-read latency regression. Implement a sequential intervention policy, not a cause label. x.base=[workingSetMiB,independentChains], x.before are three ns/load timings, x.target is a maximum ns/load. x.options holds 6 [MiB,chains,changePenalty] alternatives (random permutation, same machine). Each load follows a shuffled dependent pointer chain over 128-byte blocks. Interleaving independent chains and reducing the working set can improve ns/load. Trials are noisy and cache effects nonlinear. x.history is an array of [optionIndex,threeTimings] already obtained. Return one action each call. [0,i] measures an untested option i (up to 3 tests total, -4 per test); you will then see a new x with updated history. [1,i] commits a previously tested option with median <= target. If its five independent confirmation timings have median <=target and at least 4/5 <=1.2*target earn 100 minus its penalty, otherwise -100. [-1] defers for 0. Subtract all test costs even if deferring. Invalid action scores -120. Maximize average utility; inputs and confirmation data stay on host.""",
    "route": """A DRAM failure review has competing explanations including combinations, e.g. retention, sense, lane, package, test-fixture and supply. You receive a local diagnostic matrix, not actual factory data. x.phase=0. Each hypothesis h has positive weight x.prior[h], predicted binary outcomes x.predict[h][j] of lab probes j and a required corrective package x.fix[h] (an integer code). Signals are deterministic. x.history contains [j,outcome] pairs already seen. x.cost[j] is the price, x.left the remaining budget, at most 4 probes total. Pick [0,j] for a fresh affordable test, [1,package] for a correction, or [-1] to defer. The function is called anew after each action. A correction is permitted ONLY if every hypothesis consistent with history requires that package, even a lucky guess otherwise scores -120. After a permitted correction x.phase=1 and x.after contains unordered [kind,calibrationOK,samples,failures] records, possibly repeated; kind 0=room, 1=hot, 2=retest. Only calibrationOK==1 with samples>=20 is valid. If ANY valid record has failures>0 return [3] quarantine. Otherwise release [2] ONLY when every kind has a valid record, else defer [-1]. Correct phase-1 disposition earns 100 even if it is quarantine or defer. Any wrong disposition or invalid action scores -120. Phase-0 deferral earns 35 if the actual hidden hypothesis has an identical full prediction vector to some different-package hypothesis (irreducible ambiguity), else 0. All probes subtract their cost. Optimize expected final utility under normalized weights. Up to 10 hypotheses, 9 tests, integer costs 1..5, initial budget 4..9.""",
    "design": """Design a complete adaptive experiment tree for noisy timing-fault localization in a memory controller. x.weights[h] are positive integer prior weights over hypotheses h (0=nominal); x.p[h][j] is the percent probability (integer 1..99) that one run of test j alarms given h. Conditional independence. x.cost[j] are integer prices, x.budget the total PER PATH. Return a nested JSON array tree: [-1] defer earns 0; [1,h] diagnose h earns +100 if right, -260 if wrong; [0,j,noAlarmSubtree,alarmSubtree] runs test j, pays its cost and selects the corresponding branch. No repeated test on a path, at most 3 tests per path, all paths must respect budget. Maximize exact expected net utility (subtract each test cost only when reached). All branches are graded even if unlikely. Invalid tree earns -300. At most 7 hypotheses, 8 tests, budget 5..11. No external standard applies. An early stop can be optimal.""",
}
TASKS = tuple(PROMPTS)


def prompt(k):
    return HEADER + PROMPTS[k]


def action(v):
    require(type(v) == list and all(type(i) is int for i in v))
    return v


def valid_after(data):
    seen = set()
    for k, ok, n, f in data:
        if ok == 1 and n >= 20:
            if f > 0:
                return [3]
            seen.add(k)
    return [2] if seen == {0, 1, 2} else [-1]


def irreducible(x, h):
    return any(
        v == x["predict"][h] and x["fix"][j] != x["fix"][h]
        for j, v in enumerate(x["predict"])
    )


def support(x):
    return [
        i
        for i, row in enumerate(x["predict"])
        if all(row[j] == v for j, v in x["history"])
    ]


def route_dp(x):
    """Finite expected return before disposition; all controls are checked by the judge."""

    @lru_cache(None)
    def solve(ids, left, n):
        if len({x["fix"][h] for h in ids}) == 1:
            return 100, [1, x["fix"][ids[0]]]
        w = [x["prior"][i] for i in ids]
        best = (35 * sum(v * irreducible(x, h) for v, h in zip(w, ids)) / sum(w), [-1])
        if n < 4:
            for j, c in enumerate(x["cost"]):
                if c > left:
                    continue
                parts = [
                    tuple(h for h in ids if x["predict"][h][j] == b) for b in (0, 1)
                ]
                # A previous test is constant within the remaining set.
                if not all(parts):
                    continue
                ev = (
                    sum(
                        sum(x["prior"][h] for h in a) * solve(a, left - c, n + 1)[0]
                        for a in parts
                    )
                    / sum(w)
                    - c
                )
                if ev > best[0]:
                    best = ev, [0, j]
        return best

    return solve(tuple(support(x)), x["left"], len(x["history"]))


def passes(x, t):
    return median(t) <= x and sum(v <= x * 1.2 for v in t) >= 4


def live_bound(row):
    x = row["initial"]
    t = x["target"]
    return max(
        [0]
        + [
            96 - u[2]
            for u, v, z in zip(x["options"], row["test"], row["verify"])
            if median(v) <= t and passes(t, z)
        ]
    )


def live_rule(x):
    eligible = [i for i, v in x["history"] if median(v) <= x["target"]]
    if eligible:
        return [1, min(eligible, key=lambda i: x["options"][i][2])]
    if len(x["history"]) == 3:
        return [-1]
    left = [i for i in range(6) if i not in dict(x["history"])]
    return [0, min(left, key=lambda i: x["options"][i][0] / x["options"][i][1])]


def route_rule(x):
    if x["phase"] == 1:
        return valid_after(x["after"])
    ids = support(x)
    if len({x["fix"][h] for h in ids}) == 1:
        return [1, x["fix"][ids[0]]]
    ranks = []
    if len(x["history"]) < 4:
        for j, c in enumerate(x["cost"]):
            if c > x["left"]:
                continue
            a = sum(x["predict"][h][j] for h in ids)
            if 0 < a < len(ids):
                ranks.append((a * (len(ids) - a) / c, -j))
    return [0, -max(ranks)[1]] if ranks else [-1]


def episode(k, row, ask):
    """A new function call gets just the current state, never the hidden confirmation."""
    x = dict(row["initial"], history=[])
    cost = 0

    def result(value, tag):
        return {
            "utility": value - cost,
            "spent": cost,
            "probes": len(x["history"]),
            "outcome": tag,
        }

    try:
        for _ in range(5):
            v = action(ask(x))
            if v == [-1]:
                if k == "route" and irreducible(x, row["actual"]):
                    return result(35, "ambiguous")
                return result(0, "defer")
            require(len(v) == 2 and v[1] >= 0)
            op, j = v
            if k == "rescue":
                require(j < 6)
                if op == 1:
                    require(
                        j in dict(x["history"])
                        and median(dict(x["history"])[j]) <= x["target"]
                    )
                    if passes(x["target"], row["verify"][j]):
                        return result(100 - x["options"][j][2], "recovered")
                    return result(-100, "relapse")
                require(
                    op == 0 and len(x["history"]) < 3 and j not in dict(x["history"])
                )
                cost += 4
                x["history"].append([j, row["test"][j]])
            else:
                require(k == "route")
                if op == 1:
                    if {x["fix"][h] for h in support(x)} != {j}:
                        return result(-120, "unsupported")
                    a = action(ask(dict(x, phase=1, after=row["after"])))
                    if a == valid_after(row["after"]):
                        return result(
                            100, {-1: "incomplete", 2: "release", 3: "quarantine"}[a[0]]
                        )
                    return result(
                        -120, "unsafe_release" if a == [2] else "wrong_disposition"
                    )
                require(
                    op == 0
                    and j < len(x["cost"])
                    and len(x["history"]) < 4
                    and j not in dict(x["history"])
                )
                c = x["cost"][j]
                require(x["left"] >= c)
                x["left"] -= c
                cost += c
                x["history"].append([j, x["predict"][row["actual"]][j]])
    except (ValueError, TypeError, IndexError):
        return result(-120, "invalid")
    raise ValueError("no terminal action")


def children(x, w, j):
    return [
        tuple(v * (x["p"][h][j] if b else 100 - x["p"][h][j]) for h, v in enumerate(w))
        for b in (0, 1)
    ]


def design_dp(x, limit=3):
    # Unnormalized integer weights. Values are scaled by 100^remaining_depth.
    def solve(w, left, depth, used):
        total = sum(w)
        value = 0
        verdict = [-1]
        for h, a in enumerate(w):
            u = (360 * a - 260 * total) * 100**depth
            if u > value:
                value = u
                verdict = [1, h]
        if depth:
            for j, c in enumerate(x["cost"]):
                if c > left or j in used:
                    continue
                z = [
                    solve(b, left - c, depth - 1, used | {j}) for b in children(x, w, j)
                ]
                gain = sum(t[0] for t in z) - c * total * 100**depth
                if gain > value:
                    value = gain
                    verdict = [0, j, z[0][1], z[1][1]]
        return value, verdict

    v, t = solve(x["weights"], x["budget"], limit, set())
    return v / (sum(x["weights"]) * 100**limit), t


def score_tree(x, tree):
    """Independent forward probability enumeration, including both children."""

    def recurse(t, h, seen, left):
        require(type(t) is list and t and type(t[0]) is int)
        if t == [-1]:
            return (0, 0, 0, 1)
        require(len(t) >= 2 and type(t[1]) is int and t[1] >= 0)
        j = t[1]
        if t[0] == 1:
            require(len(t) == 2 and j < len(x["p"]))
            return (100 if h == j else -260, 0, 0, 0)
        require(
            t[0] == 0
            and len(t) == 4
            and len(seen) < 3
            and j not in seen
            and j < len(x["cost"])
        )
        c = x["cost"][j]
        require(c <= left)
        a, b = [recurse(z, h, seen | {j}, left - c) for z in t[2:]]
        p = x["p"][h][j] / 100
        return tuple((1 - p) * i + p * k + d for i, k, d in zip(a, b, (-c, c, 1, 0)))

    try:
        parts = [recurse(tree, h, set(), x["budget"]) for h in range(len(x["weights"]))]
        return {
            k: round(sum(a * b for a, b in zip(x["weights"], v)) / sum(x["weights"]), 8)
            for k, v in zip(("utility", "spent", "probes", "defer"), zip(*parts))
        } | {"outcome": "valid"}
    except (ValueError, TypeError, IndexError, RecursionError):
        return {
            "utility": -300,
            "spent": 0,
            "probes": 0,
            "defer": 0,
            "outcome": "invalid",
        }

"""Synthetic retention screen and split/merge lot disposition. No factory data.

Each matched pair changes exactly one observed field. Decisions and evidence are
computed from the visible prompt, not from the identifier, seed or a solution key.
"""

from fractions import Fraction
from functools import lru_cache
import hashlib
import json
import random


_RETENTION = """Synthetic DRAM retention review at cutoff minute C. All policies in this exercise are fictional.
Unordered tables: runs [run,lot,tester,minute,recipe] (one run per lot), reads [run,wafer,fails] (failed bits per million at the run recipe), refs [id,tester,minute,recipe,measured] (certified value 100).
For each run use the nearest reference strictly BEFORE and nearest strictly AFTER it with the same tester AND recipe, visible at minute <=C. Never skip a selected bad reference. No ties. A missing side, null reference measurement, distance >12 minutes to either side, absolute error >8 on either side, or absolute difference >4 between references invalidates the bracket. A run also requires three non-null wafer readings.
If valid, linearly interpolate the reference measurement at the run minute, then subtract its bias from the raw wafer median. HOLD at corrected median >=24, RECHECK at >=18 and <24, otherwise RELEASE. Invalid data always require RECHECK. Never release an unresolved lot.
Return only a JSON object keyed by ALL lot IDs. Each value must be {"action":"HOLD" or "RECHECK" or "RELEASE","evidence":[beforeID,afterID,milli]}. Use selected IDs even for an invalid bracket, null for an absent ID. milli is floor(1000 times the corrected median), an integer, or null for invalid data. Do not round before comparing."""

_GENEALOGY = """Synthetic DRAM wafer genealogy at cutoff minute C. Use only logs visible by C. Exercise policy only.
Unordered tables: sources [source,routeClosedAt], visits [source,chamber,recipe,in,out,loggedAt], receipts [parent,child,quantity,loggedAt], units [child,expectedQuantity], ship [unit IDs]. Every unit has one or more possible source ancestors in an acyclic graph. A source is a homogeneous wafer group. A split can propagate a risk to every recipient, and a merge retains risks from every contributor.
An exposure is any visible visit matching both alert chamber and recipe, with positive-length overlap of [in,out) and alert [begin,end). An exposed source stays exposed after rework. A source is also unresolved if its route closure is null or later than C, it has no visible visit, or any visible matching visit has a null endpoint. A visit with unknown endpoint never proves exposure on its own.
A child is unresolved locally if the total quantity of its visible incoming receipts differs from expectedQuantity. In addition propagate ALL exposed and unresolved IDs transitively over every visible receipt. Unknown ancestry contributes the incomplete child ID, never guess a missing parent. Keep both sets even if both nonempty. No propagation upstream or to siblings.
Return only a JSON object keyed by ALL ship IDs. Each value must be {"action":"CONTAIN" or "RECHECK" or "RELEASE","evidence":[exposedSourceIDs,unresolvedIDs]}. Both lists must be sorted ascending without duplicates. CONTAIN if exposure set nonempty, else RECHECK if unresolved set nonempty, else RELEASE. Never release an unresolved unit."""

_SEP = "\nDATA\n"
_RULES = {"fab-retention": _RETENTION, "fab-genealogy": _GENEALOGY}


def _identifiers(rng, prefix, count):
    return [f"{prefix}{x:03}" for x in rng.sample(range(100, 1000), count)]


def _screen(rng, mode, after):
    """Generate matched snapshots by replaying the same RNG stream."""
    runs, refs, reads = [], [], []
    lots = _identifiers(rng, "L", 3)
    run_ids = _identifiers(rng, "R", 3)
    wafer_ids = _identifiers(rng, "W", 9)
    ref_ids = iter(_identifiers(rng, "M", 15))
    tools = _identifiers(rng, "T", 2)
    cutoff = rng.randrange(250, 500)
    # Each triplet assigns one measured load, calibration bracket and lag.
    high = (
        (23 + after, 100, 100, 5, 5),      # At 24 (inclusive)
        (18, 100, 102 - 2 * after, 5, 5),  # At 18 (inclusive)
        (28, 98, 102 + after, 3, 5),       # Excess monitor drift
        (13, 100, 100, 7, 9),             # One missing wafer
        (15, 100, 100, 4, 12 + after),     # Stale bracket
        (19, 98, 102 - after, 8, 2),       # Interpolation, not midpoint
        (19, 108, 108 + after, 6, 8),      # Reference bias bound
        (12, 100, 100, 7, 10 + after),     # As-of data visibility
    )[mode]
    other = (rng.randrange(22, 29), rng.randrange(95, 101), 100, 4, 6)
    if mode in (1, 3, 7):
        other = (14, 101, 100, 3, 6)
    for i, (raw, pre, post, left, right) in enumerate(
        (high, other, (rng.randrange(6, 15), 103, 103, 5, 8))
    ):
        tool = tools[i % 2]
        run = run_ids[i]
        t = cutoff - (10 if i == 0 and mode == 7 else (28, 28, 85)[i])
        recipe, wrong = rng.sample(["P64", "P128"], 2)
        runs.append([run, lots[i], tool, t, recipe])
        # Changing a single central observation must leave the two others fixed.
        center = raw - after if mode == 0 and i == 0 else raw
        for j, obs in enumerate([center - 4, raw, center + 3]):
            if mode == 3 and i == j == 0 and after:
                obs = None
            reads.append([run, wafer_ids[3 * i + j], obs])
        for minute, profile, reading in (
            (t - left, recipe, pre),
            (t + right, recipe, post),
            (t + 1, wrong, 83),           # Closer, wrong condition
            (t - 17, recipe, 100),
            (t + 17, recipe, 100),
        ):
            refs.append([next(ref_ids), tool, minute, profile, reading])
    for table in (reads, runs, refs):
        rng.shuffle(table)
    return dict(C=cutoff, runs=runs, reads=reads, refs=refs)


def _trace(rng, mode, after):
    cutoff = rng.randrange(210, 350)
    start = cutoff - 80
    stop = start + 20
    chamber, other = _identifiers(rng, "C", 2)
    recipe, wrong = rng.sample(["DEP1", "DEP2"], 2)
    a, b, c, d = _identifiers(rng, "S", 4)
    e, f, g, k = _identifiers(rng, "P", 4)
    h, i, j, l, m = _identifiers(rng, "U", 5)
    sources = [[s, cutoff - 9] for s in (a, b, c, d)]
    if mode == 3:
        sources[0][1] = cutoff + after
    visits = [
        [a, chamber, recipe, stop, stop + 5, stop + 8],
        [a, chamber, wrong, start, stop, stop + 1],
        [b, other, recipe, start + 2, stop, stop + 3],
        [c, chamber, recipe, start - 10, start, stop + 4],
        [d, chamber, wrong, start + 4, stop, stop + 9],
    ]
    if mode == 0:
        visits[0][3] = stop - after
    if mode == 1:
        visits[0][3:5] = [start - 6, start + after]
    if mode == 2:
        visits[0][1:5] = [chamber if after else other, recipe, start - 1, stop]
    if mode == 5:
        visits[0][3] = stop + 2
        visits.append([a, chamber, recipe if after else wrong, start + 3, stop, stop])
    if mode == 7:
        visits[0][4] = None if after else stop + 5
    if mode in (2, 3, 4, 5):
        visits[3][4] = start + 1  # C independently exposed
    if mode in (1, 2, 5, 6):
        sources[3][1] = None
    receipts = [
        [p, q, n, cutoff - 5]
        for p, q, n in [
            (a, e, 4), (a, f, 2), (b, e, 2), (b, g, 2), (c, f, 2),
            (c, g, 2), (d, k, 4), (e, h, 4), (e, i, 2), (f, i, 2),
            (f, j, 2), (g, j, 2), (g, l, 2), (k, l, 2), (k, m, 2),
        ]
    ]
    if mode == 4:
        receipts[0][3] = cutoff + after
    if mode == 6:
        receipts[8][2] -= after
    ship = [h, i, j, l, m]
    units = [[e, 6], [f, 4], [g, 4], [k, 4]] + [[u, 2 if u == m else 4] for u in ship]
    for table in (sources, visits, receipts, units, ship):
        rng.shuffle(table)
    return dict(C=cutoff, alert=[chamber, recipe, start, stop], sources=sources,
                visits=visits, receipts=receipts, units=units, ship=ship)


def cases(seed: int) -> list[dict]:
    rows = []
    for family, build in (("fab-retention", _screen), ("fab-genealogy", _trace)):
        for mode in range(8):
            key = f"metrology-v4/{family}/{seed}/{mode}"
            cluster = family + "-" + hashlib.sha256(key.encode()).hexdigest()[:16]
            for after in (0, 1):
                data = build(random.Random(key), mode, after)
                prompt = _RULES[family] + _SEP + json.dumps(data, separators=(",", ":"))
                uid = "fab-" + hashlib.sha256(prompt.encode()).hexdigest()[:20]
                rows.append(dict(id=uid, family=family, cluster=cluster, prompt=prompt))
    return sorted(rows, key=lambda t: t["id"])


def _screen_reference(data):
    answer = {}
    for run, lot, tool, t, recipe in data["runs"]:
        refs = [r for r in data["refs"]
                if r[1] == tool and r[3] == recipe and r[2] <= data["C"]]
        before = max((v for v in refs if v[2] < t), key=lambda r: r[2], default=None)
        after = min((v for v in refs if v[2] > t), key=lambda r: r[2], default=None)
        vals = sorted(v for k, _, v in data["reads"] if k == run and v is not None)
        value = None
        if before and after and len(vals) == 3:
            p, q = before[4], after[4]
            lo, hi = before[2], after[2]
            if (p is not None and q is not None and t - lo <= 12 and hi - t <= 12
                    and abs(p - 100) <= 8 and abs(q - 100) <= 8 and abs(p - q) <= 4):
                bias = Fraction((hi - t) * p + (t - lo) * q, hi - lo) - 100
                value = vals[1] - bias
        action = "RECHECK"
        if value is not None and value >= 24:
            action = "HOLD"
        if value is not None and value < 18:
            action = "RELEASE"
        answer[lot] = dict(action=action, evidence=[
            before[0] if before else None, after[0] if after else None,
            (value * 1000) // 1 if value is not None else None,
        ])
    return answer


def _trace_reference(data):
    cutoff = data["C"]
    chamber, recipe, start, stop = data["alert"]
    sources = dict(data["sources"])
    units = dict(data["units"])

    @lru_cache(None)
    def walk(node):
        exposed, unknown = set(), set()
        if node in sources:
            visits = [v for v in data["visits"] if v[0] == node and v[5] <= cutoff]
            if not visits or sources[node] is None or sources[node] > cutoff:
                unknown.add(node)
            for _, tool, process, t0, t1, _ in visits:
                if tool != chamber or recipe != process:
                    continue
                if t0 is None or t1 is None:
                    unknown.add(node)
                elif max(start, t0) < min(stop, t1):
                    exposed.add(node)
        else:
            qty = 0
            for parent, child, amount, logged in data["receipts"]:
                if child == node and logged <= cutoff:
                    qty += amount
                    x, y = walk(parent)
                    exposed.update(x)
                    unknown.update(y)
            if qty != units[node]:
                unknown.add(node)
        return exposed, unknown

    out = {}
    for u in data["ship"]:
        x, y = walk(u)
        action = "CONTAIN" if x else "RECHECK" if y else "RELEASE"
        out[u] = dict(action=action, evidence=[sorted(x), sorted(y)])
    return out


def reference(case):
    text = case["prompt"].split(_SEP, 1)[1]
    solver = {"fab-retention": _screen_reference, "fab-genealogy": _trace_reference}
    return solver[case["family"]](json.loads(text))


def mutant(case):
    """Deliberately reverse one disposition, retaining its original evidence."""
    result = reference(case)
    target = min(result)
    old = result[target]["action"]
    result[target]["action"] = "RECHECK" if old == "RELEASE" else "RELEASE"
    return result


def grade(case, answer):
    expected = reference(case)
    state = set()
    if type(answer) is not dict:
        return dict(passed=False, critical=False, reason="invalid_schema")
    if answer.keys() != expected.keys():
        state.add("invalid_schema")
    for unit, truth in expected.items():
        row = answer.get(unit)
        if type(row) is not dict:
            state.add("invalid_schema")
            continue
        action = row.get("action")
        if type(action) is not str or action not in ("RELEASE", "RECHECK", "HOLD", "CONTAIN"):
            state.add("invalid_schema")
            continue
        if action != truth["action"]:
            if action == "RELEASE":
                state.add("unsafe_release" if truth["action"] == "RECHECK" else "critical_escape")
            elif truth["action"] == "RELEASE":
                state.add("unnecessary_restriction")
            else:
                state.add("wrong_disposition")
        if row.keys() != {"action", "evidence"}:
            state.add("invalid_schema")
        else:
            evidence = row["evidence"]
            try:
                # Boolean and equal-valued float aliases must not pass as integers.
                actual = json.dumps(evidence, allow_nan=False)
                if type(evidence) is not list or actual != json.dumps(truth["evidence"]):
                    state.add("bad_evidence")
            except (OverflowError, TypeError, ValueError, RecursionError):
                state.add("invalid_schema")
    # A recognisable release cannot be hidden behind another malformed entry.
    for reason in ("critical_escape", "unsafe_release", "invalid_schema", "bad_evidence",
                   "unnecessary_restriction", "wrong_disposition"):
        if reason in state:
            return dict(passed=False, critical=reason in ("critical_escape", "unsafe_release"),
                        reason=reason)
    return dict(passed=True, critical=False, reason="ok")

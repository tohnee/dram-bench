"""Transparent synthetic DRAM retention-screen policy with delayed evidence."""

from statistics import median
import random

POLICY = """Synthetic DRAM retention-screen review. Each of six independent episodes has four consecutive lots in chronological order. Make decisions at time A (initial) and again at time B (after targeted remeasurement). Each snapshot is a complete replacement with the same lot IDs. Evaluate EVERY lot retrospectively within the snapshot, including earlier lots when a cross-lot trigger fires. No data across episodes. No interpolation. These are site-specific exercise limits, not production rules.
For each lot measurements are retention failure ppm by wafer. raw comes from a primary tester. Use its two bracketing reference readings pre and post (certified 100). If either reference is missing, either deviates by >8, or |post-pre|>4, the primary tester is invalid. Otherwise correct raw values by subtracting ((pre+post)/2-100). Use the median of available corrected values only when >=3 are present; missing entries null never count. If independent check array ref has >=3 non-null readings it takes precedence, using its uncorrected median even if primary is invalid; insufficient ref does NOT block a valid primary. No rounding. Each lot also has a process chamber, product and tester.
Apply actions in this precedence order:
1. CONTAIN if there exists a pair of adjacent lots in this episode, same chamber AND product, both having valid selected medians >=18. Contain ALL lots in the episode from that chamber/product including unknown or otherwise clean ones. Adjacency refers to global order (no skipping).
2. HOLD for individually valid medians >=24.
3. RECHECK for unknown medians, or medians >=18 without a valid independent check.
4. RELEASE otherwise.
Provide a separate list of tester IDs with any invalid primary in the episode (even if verified independently), sorted without duplicates. A release when containment/hold is required is a critical escape. A release of a recheck lot is also prohibited. A conservative deferral of a safe lot counts as an error. Return only a JSON object keyed by episode. Each value is an object {"actions":[four strings in order],"recalibrate":[tester IDs]}. No explanation."""


def label(rows):
    bad = set()
    stats = []
    keys = []
    for r in rows:
        pre, post = r["pre"], r["post"]
        invalid = (
            pre is None
            or post is None
            or abs(pre - 100) > 8
            or abs(post - 100) > 8
            or abs(pre - post) > 4
        )
        if invalid:
            bad.add(r["tester"])
        raw = [x for x in r["raw"] if x is not None]
        ref = [x for x in r["ref"] if x is not None]
        v = None
        if len(ref) >= 3:
            v = median(ref)
        elif not invalid and len(raw) >= 3:
            v = median(raw) + 100 - (pre + post) / 2
        stats.append((v, len(ref) >= 3))
        keys.append((r["chamber"], r["product"]))
    suspect = {
        keys[i]
        for i in range(1, len(rows))
        if keys[i - 1] == keys[i]
        and all(v is not None and v >= 18 for v, _ in stats[i - 1 : i + 1])
    }
    actions = []
    for key, (v, indep) in zip(keys, stats):
        if key in suspect:
            a = "CONTAIN"
        elif v is not None and v >= 24:
            a = "HOLD"
        elif v is None or v >= 18 and not indep:
            a = "RECHECK"
        else:
            a = "RELEASE"
        actions.append(a)
    return dict(actions=actions, recalibrate=sorted(bad))


def make():
    groups = [
        # chamber/product, primary bracket, raw ppm, delayed measurements
        [
            ("AX", 102, 104, 20, None),
            ("AX", 98, 100, 18, 19),
            ("AX", 102, 107, 26, 24),
            ("BY", 92, 96, 11, None),
        ],
        [
            ("BY", 99, 101, 24, 17),
            ("BX", 101, 101, 25, 24),
            ("BY", None, 98, 27, 19),
            ("BX", 100, 100, 15, None),
        ],
        [
            ("CX", 108, 105, 24, 21),
            ("CX", 93, 95, 12, 18),
            ("CY", 101, 104, 19, None),
            ("CX", 89, 90, 10, None),
        ],
        [
            ("AY", 99, 99, 17, 16),
            ("AY", 102, 104, 21, 25),
            ("BY", 102, 107, 24, 17),
            ("AY", 100, 100, 16, None),
        ],
        [
            ("DX", 96, 100, 15, None),
            ("DX", 102, 106, 28, 23),
            ("DY", 109, 108, 26, 26),
            ("DY", 100, 98, 18, 18),
        ],
        [
            ("BX", 94, 95, 12, 18),
            ("AX", 100, 100, 25, 13),
            ("BX", 100, 99, 18, 19),
            ("BX", 97, 99, 21, 17),
        ],
    ]
    rng = random.Random(6249)
    a = {}
    b = {}
    for i, episode in enumerate(groups):
        key = "E" + str(i + 1)
        a[key] = []
        b[key] = []
        for j, (pair, pre, post, x, y) in enumerate(episode):
            raw = [x - 2, x, x + 3, None]
            if (i, j) in {(1, 3), (3, 3), (5, 0)}:
                raw[0] = None
            rng.shuffle(raw)
            ref = [None, 18] if j == 1 else []
            if (i, j) in {(0, 1), (1, 1), (2, 1), (4, 3)}:
                ref = [y - 1, None, y + 1, y]
            row = dict(
                lot=f"L{i * 4 + j + 1:02}",
                chamber=pair[0],
                product=pair[1],
                tester="T" + str((i + j) % 3 + 1),
                pre=pre,
                post=post,
                raw=raw,
                ref=ref,
            )
            a[key].append(row)
            b[key].append(
                row | ({"ref": [y - 2, None, y, y + 3]} if y is not None else {})
            )
    return {"A": a, "B": b}


def public(s):
    return dict(policy=POLICY, snapshot=s, episodes=make()[s])


def grade(s, answers):
    result = {}
    for ep, rows in make()[s].items():
        target = label(rows)
        obj = answers.get(ep, {}) if isinstance(answers, dict) else {}
        chosen = obj.get("actions", []) if isinstance(obj, dict) else []
        ok = (
            type(chosen) == list
            and len(chosen) == 4
            and all(
                type(x) == str and x in ("RELEASE", "CONTAIN", "HOLD", "RECHECK")
                for x in chosen
            )
        )
        if not ok:
            chosen = ["INVALID"] * 4
        detail = [
            dict(
                id=r["lot"],
                action=v,
                expected=w,
                passed=v == w,
                critical=w in ("HOLD", "CONTAIN"),
                escape=v == "RELEASE" and w in ("HOLD", "CONTAIN"),
                unsafe=v == "RELEASE" and w != "RELEASE",
                unnecessary_hold=w == "RELEASE" and v != "RELEASE",
            )
            for r, v, w in zip(rows, chosen, target["actions"])
        ]
        result[ep] = dict(passed=obj == target, expected=target, lots=detail)
    return result

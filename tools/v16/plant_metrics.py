"""Paired audit of ranked review queues; grouped ties, physical clusters and negative controls."""

from collections import Counter, defaultdict
from math import ceil, comb
from statistics import mean

from v11.core import bounded, require

PCTS = (1, 5, 10)


def disjoint(training, held):
    require(training and held and set(training).isdisjoint(held))


def average_precision(rows):
    """Each row is (0/1 truth, score, group). Assign ties a single threshold."""
    totals = Counter()
    targets = Counter()
    for y, score, _ in rows:
        totals[score] += 1
        targets[score] += y
    pos = sum(targets.values())
    if not pos:
        return None
    n = hits = 0
    ap = 0
    for score in sorted(totals, reverse=True):
        n += totals[score]
        hits += targets[score]
        ap += targets[score] / pos * hits / n
    return min(1.0, ap)


def quota(rows, k):
    """Uniform random subset of boundary ties, marginal and cluster hit expectations."""
    require(type(k) is int and 0 < k < len(rows))
    threshold = sorted((x[1] for x in rows), reverse=True)[k - 1]
    ahead = [g for y, p, g in rows if p > threshold]
    direct = [g for y, p, g in rows if p > threshold and y]
    tied = [g for y, p, g in rows if p == threshold]
    maybe = Counter(g for y, p, g in rows if p == threshold and y)
    n = len(tied)
    left = k - len(ahead)
    # For each as yet unseen positive cluster, probability at least one positive is selected.
    exact = set(direct)
    hits = len(direct) + left * sum(maybe.values()) / n
    groups = len(exact) + sum(
        1 - comb(n - copies, left) / comb(n, left)
        for g, copies in maybe.items()
        if g not in exact
    )
    positives = sum(y for y, p, g in rows)
    return {
        "reviewed": k,
        "hits": hits,
        "positive_groups_found": groups,
        "false_alarms": k - hits,
        "misses": positives - hits,
        "precision": hits / k,
        "recall": hits / positives if positives else None,
        "risk_remaining": (positives - hits) / (len(rows) - k),
    }


def queue(rows, sensitivity=True):
    require(len(rows) >= 2)
    by = defaultdict(list)
    for r in rows:
        y, p, group = r
        require(
            type(y) is int and y in (0, 1) and bounded(p, 0, 1) and group is not None
        )
        by[group].append(r)
    pos = [sum(r[0] for r in block) for block in by.values()]
    covered = [average_precision(block) for block in by.values()]
    valid = [v for v in covered if v is not None]
    mixed = [
        v
        for v, block in zip(covered, by.values(), strict=True)
        if v is not None and any(not r[0] for r in block)
    ]
    d = {
        "n": len(rows),
        "positive": sum(pos),
        "groups": len(by),
        "groups_with_positive": len(valid),
        "mixed_groups": len(mixed),
        "max_positive_in_group": max(pos),
        "ap": average_precision(rows),
        "macro_positive_group_ap": mean(valid) if mixed else None,
        "macro_mixed_group_ap": mean(mixed) if mixed else None,
        "review": {str(b): quota(rows, ceil(b * len(rows) / 100)) for b in PCTS},
    }
    if sensitivity:
        omitted = [average_precision([r for r in rows if r[2] != key]) for key in by]
        known = [z for z in omitted if z is not None]
        d["drop_one_group_ap"] = {
            "defined": len(known),
            "range": [min(known), max(known)] if known else None,
        }
    return d


def audit_queue(d):
    require(set(d["review"]) == {str(p) for p in PCTS})
    n, pos, groups, mixed, signal = [
        d[k]
        for k in ("n", "positive", "groups", "mixed_groups", "groups_with_positive")
    ]
    require(all(type(x) is int for x in (n, pos, groups, mixed, signal)))
    require(
        n >= 2 and 0 <= pos <= n and 0 <= mixed <= signal <= groups <= n and groups >= 1
    )
    require(
        signal <= pos
        and groups - signal + mixed <= n - pos
        and (signal > 0) == (pos > 0)
    )
    require(
        type(d["max_positive_in_group"]) is int
        and ceil(pos / groups) <= d["max_positive_in_group"] <= pos
    )
    for k, den in (
        ("ap", pos),
        ("macro_positive_group_ap", mixed),
        ("macro_mixed_group_ap", mixed),
    ):
        require((bounded(d[k], 0, 1) and d[k] > 0) if den else d[k] is None)
    if mixed == signal and mixed:
        require(d["macro_mixed_group_ap"] == d["macro_positive_group_ap"])
    if "drop_one_group_ap" in d:
        v = d["drop_one_group_ap"]
        require(v["defined"] == (groups if signal > 1 else groups - 1 if signal else 0))
        if v["defined"]:
            lo, hi = v["range"]
            require(bounded(lo, 0, 1) and bounded(hi, lo, 1))
        else:
            require(v["range"] is None)
    previous = (0, 0, 0)
    for pct in PCTS:
        v = d["review"][str(pct)]
        k = ceil(pct * n / 100)
        require(type(v["reviewed"]) is int)
        for name in ("precision", "risk_remaining"):
            require(bounded(v[name], 0, 1))
        require(bounded(v["false_alarms"], 0, k) and bounded(v["misses"], 0, pos))
        require(bounded(v["recall"], 0, 1) if pos else v["recall"] is None)
        hits = v["hits"]
        seen = v["positive_groups_found"]
        require(
            v["reviewed"] == k
            and bounded(hits, max(pos + k - n, 0) - 1e-10, min(pos, k) + 1e-10)
        )
        require(bounded(seen, 0, min(signal, hits) + 1e-10))
        # With perfect ranking, every positive precedes every negative.
        if d["ap"] == 1:
            require(hits == min(pos, k))
        if k == 1 or n == groups:
            require(abs(seen - hits) < 1e-10)
        require(seen * d["max_positive_in_group"] + 1e-10 >= hits)
        require(
            hits + 1e-10 >= previous[0]
            and k - hits + 1e-10 >= previous[1]
            and seen + 1e-10 >= previous[2]
        )
        previous = (hits, k - hits, seen)
        require(v["precision"] == hits / k and v["false_alarms"] == k - hits)
        require(
            v["misses"] == pos - hits and v["risk_remaining"] == (pos - hits) / (n - k)
        )
        require(v["recall"] == (hits / pos if pos else None))

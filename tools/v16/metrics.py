"""Strict binary labels. All ranking statistics are invariant to row order within a tie."""

from collections import Counter, defaultdict
from statistics import mean

from v11.core import bounded, require


def check(p, y):
    require(len(p) == len(y) > 0 and all(bounded(v, 0, 1) for v in p))
    require(all(type(a) is int and a in (0, 1) for a in y))


def rank(scores, outcomes, k):
    require(type(k) is int and 0 <= k <= len(scores) == len(outcomes))
    require(all(bounded(v, -1e16, 1e16) for v in scores))
    require(all(type(t) is int and t in (0, 1) for t in outcomes))
    pos = sum(outcomes)
    n = Counter(scores)
    b = Counter(p for p, y in zip(scores, outcomes, strict=True) if y)
    area = tp = tot = hit = 0
    for v in sorted(n, reverse=True):
        hit += b[v] * min(n[v], max(k - tot, 0)) / n[v]
        tp += b[v]
        tot += n[v]
        area += tp / tot * b[v]
    return {
        "AP": area / pos if pos else None,
        "review": k,
        "hits": hit,
        "recall": hit / pos if pos else None,
        "precision": hit / k if k else None,
    }


def measures(p, y):
    check(p, y)
    n, b = len(p), sum(y)
    release = [t for v, t in zip(p, y, strict=True) if v <= 1 / 9]
    r, e = len(release), sum(release)
    return {
        "n": n,
        "positive": b,
        "brier": mean((t - v) ** 2 for v, t in zip(p, y, strict=True)),
        "release": r,
        "miss": e,
        "miss_rate": e / b if b else None,
        "residual": e / r if r else None,
        "false_hold": n - b - r + e,
        "coverage": r / n,
        "net": (r - 9 * e) / n,
    }


def ticket(rows, keep, prob=None):
    out = {}
    for name, ids in (("disjoint_v6", keep), ("overlap_sensitivity", range(len(rows)))):
        y = [rows[i]["y"][0] for i in ids]
        if prob is not None:
            p = [prob[i][0] for i in ids]
            a = measures(p, y)
        else:
            p = [rows[i]["x"]["query"][0] for i in ids]
            a = {"n": len(y), "positive": sum(y)}
        out[name] = a | rank(p, y, len(y) // 20)
    return out


def retention(rows, pred=None):
    deck = defaultdict(list)
    for j, row in enumerate(rows):
        if pred is None:
            x = [v[-1] for v in row["x"]["rows"]]
            p = [sum(a < w for a in x) + (x.count(w) - 1) / 2 for w in x]
        else:
            p = pred[j]
            check(p, row["y"])
        deck[row["group"]].extend(zip(p, row["y"], strict=True))
    out = []
    for group in deck.values():
        p, y = zip(*group, strict=True)
        n = len(y)
        a = measures(p, y) if pred is not None else {"n": n, "positive": sum(y)}
        q = n // 2
        out.append(a | {"weak_half": rank([-v for v in p], y, q)["hits"] / q})
    return {
        "module_macro": mean(r["weak_half"] for r in out),
        "modules": out,
        "worst": max(r["weak_half"] for r in out),
    }


def host_metrics(pred, rounds):
    p = [v[0] for v in pred]
    ms = [measures(p, y) for y in rounds]
    return {"mean_brier": mean(z["brier"] for z in ms), "by_window": ms}

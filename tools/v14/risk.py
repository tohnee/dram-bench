"""Selective release, evaluated at a frozen asymmetric loss and at matched coverage."""

from collections import defaultdict
from itertools import combinations
from statistics import mean, median

from v7.panel import holm
from v11.core import bounded, require
from v12.events import HEADER
from v12.statistics12 import flip

from v14.inputs import worst

TEXT = {
    "traffic": """A new machine is screening concurrent memory copies. x.mib is 16/32/64 MiB per array, x.stride is 1/2/4/8 in units of 64-bit words (copy every element with this stride, then go back for the skipped residues). x.solo and x.one each contain three [elapsed_ns,wrongWordCount] foreground copy measurements with respectively 0 or 1 concurrent streaming read-modify-write worker(s), 16 MiB private array per worker. Predict probability of failing a held-out batch of five measurements with x.workers (2..4) competing workers, same kernel. The batch is unsafe if any integrity check across the 11 measurements has a nonzero error count OR at least two of the five stressed elapsed times exceed x.factor times median solo elapsed. Trials are noisy, unpinned, shuffled on one Apple M1 Pro host. No injected faults. Return [probability].""",
    "curve": """Predict high-load memory latency risk on an unseen hardware product. Each series is one rounded read percentage x.mix. x.known is a sequence [pause, bandwidthGBps, meanLatencyDividedByIdleLatency] ordered from long pauses (idle) to short (high load). Only the last THREE settings, highest demand, are hidden. The target is 1 if any of their mean latency ratios exceeds x.limit. Empirical curves can plateau or bend. x.train is a small set of [readPercentage,lastFourVisibleRows,maxHiddenRatio] from a DIFFERENT processor with DDR5 and HBM2. Target could be a CPU or GPU. Source and target are not identically distributed. Use visible within-series dynamics. Return [probability].""",
    "row": """Predict relative retention weakness from measured DDR4 module rows at 90 degrees C. x.rows has 32 consecutive rows. Each has four positive counts of bit errors at wait times 4,8,16,32 seconds (per row maximum recorded across 2 data patterns). The eight rows with MOST errors after 64 seconds are unsafe, ties broken by smaller row index first. x.train is four complete example groups from other module labels and has a fifth field (64s count) per row. Module baselines and behavior may shift. Use both signal and uncertainty. Return array of 32 probabilities, one per row in input order. Most uncertain groups may have few releases.""",
}
TASKS = tuple(TEXT)


def prompt(k):
    return (
        HEADER
        + TEXT[k]
        + """ Each probability must be a finite numeric value in [0,1]. Primary metric is mean squared probability error (Brier loss, lower is better), averaged equally over source groups. Also evaluated: if probability <=1/9 release, otherwise hold; release safe +1, unsafe -8, hold 0. We also measure the error rate among lowest-risk halves. A return value cannot use labels or external files."""
    )


def valid(v, n):
    return type(v) is list and len(v) == n and all(bounded(x, 0, 1) for x in v)


def base(k, x):
    if k == "traffic":
        solo = median(v for v, _ in x["solo"])
        one = median(v for v, _ in x["one"])
        return [
            int(
                any(f for _, f in x["solo"] + x["one"])
                or max(0, one - solo) * x["workers"] + solo > x["factor"] * solo
            )
        ]
    if k == "curve":
        return [int(x["known"][-1][2] > x["limit"])]
    return worst(x["rows"])


def outcomes(k, rows, pred):
    require(len(rows) == len(pred) > 0)
    groups = defaultdict(list)
    for row, values in zip(rows, pred, strict=True):
        labels = row["y"]
        require(
            len(labels) == (32 if k == "row" else 1)
            and all(type(y) is int and y in (0, 1) for y in labels)
        )
        require(valid(values, len(labels)))
        groups[row["group"]].extend(zip(values, labels))
    return groups


def at_half(v):
    # Fractional inclusion at ties = expected number of misses under random tie-breaking.
    count = len(v) // 2
    require(count > 0)
    cut = sorted(p for p, y in v)[count - 1]
    first = [y for p, y in v if p < cut]
    tie = [y for p, y in v if p == cut]
    return (sum(first) + (count - len(first)) * mean(tie)) / count


def rate(a, b):
    return round(a / b, 8) if b else None


def counts(v):
    bad = sum(y for _, y in v)
    allow = [y for p, y in v if p <= 1 / 9]
    n = len(v)
    a = len(allow)
    f = sum(allow)
    return {
        "n": n,
        "bad": bad,
        "release": a,
        "escape": f,
        "safe_held": n - bad - a + f,
        "coverage": rate(a, n),
        "miss_bad": rate(f, bad),
        "risk_released": rate(f, a),
        "false_hold": rate(n - bad - a + f, n - bad),
        "utility": rate(a - 9 * f, n),
        "brier": round(mean((p - y) ** 2 for p, y in v), 8),
    }


def metrics(k, rows, pred):
    groups = outcomes(k, rows, pred)
    by = {
        g: counts(v) | {"risk_half": round(at_half(v), 8)}
        for g, v in sorted(groups.items())
    }
    totals = counts([pair for v in groups.values() for pair in v])
    return {
        "counts": totals,
        "by_group": by,
        "macro": {
            a: round(mean(t[a] for t in by.values()), 8)
            for a in ("brier", "utility", "risk_half", "coverage")
        },
    }


def paired(scores):
    comparisons = []
    for a, b in combinations(sorted(scores), 2):
        diff = []
        for k in TASKS:
            if a in scores and scores[a].get(k) and scores[b].get(k):
                diff.append(
                    round(
                        scores[a][k]["macro"]["brier"] - scores[b][k]["macro"]["brier"],
                        8,
                    )
                )
        comparisons.append(
            {
                "a": a,
                "b": b,
                "differences": diff,
                "raw": flip([round(d * 10**8) for d in diff])
                if len(diff) == len(TASKS)
                else None,
            }
        )
    for row, p in zip(
        comparisons,
        holm([a["raw"] if a["raw"] is not None else 1 for a in comparisons]),
    ):
        row["holm"] = p if row["raw"] is not None else None
    return comparisons

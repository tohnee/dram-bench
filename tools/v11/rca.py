"""B109 appendix-inspired synthetic falsification tests. No fab traces or original scores."""

import random
from collections import defaultdict, Counter
from statistics import mean
from v11.core import require, output, sha, encode, strict_pairs


# x=[stage,rows]. Outcomes identify final excursion, not intermediate causes.
# Stage 0: focus, thermal anomaly, CD1, CD2. Stage 1/2: exposure A, B, fail flag.
def cases():
    rng = random.Random(1109)
    for stage in range(3):
        for seed in range(12):
            for mode in ("interaction", "single", "none", "insufficient"):
                rows = []
                if stage == 0:
                    for i in range(25):
                        treated = i < 7
                        cd1 = treated and mode == "single"
                        cd2 = treated and mode != "none"
                        rows.append(
                            [
                                rng.gauss(3.7 * treated, 0.4),
                                rng.gauss(-1.8 * treated, 0.4),
                                None
                                if mode == "insufficient"
                                else rng.gauss(2.3 * cd1, 0.65),
                                rng.gauss(2.4 * cd2, 0.65),
                            ]
                        )
                    cause = "etch" if mode == "interaction" else "litho"
                else:
                    for a in (0, 1):
                        for b in (0, 1):
                            # Remove comparison paths, retaining the same excursion data on the diagonal.
                            if mode == "insufficient" and a != b:
                                continue
                            for i in range(8):
                                positive = (
                                    (a and b)
                                    if mode in ("interaction", "insufficient")
                                    else a and mode == "single"
                                )
                                levels = (
                                    [rng.gauss(1.65 * k, 0.48) for k in (a, b)]
                                    if stage == 1
                                    else [a, b]
                                )
                                rows.append(
                                    [
                                        *levels,
                                        int(
                                            rng.random() < (0.66 if positive else 0.09)
                                        ),
                                    ]
                                )
                    cause = (
                        ["", "cvd_cmp", "etch3_cvdB"][stage]
                        if mode == "interaction"
                        else ["", "cvd", "etch3"][stage]
                    )
                rng.shuffle(rows)
                yield (
                    [stage, rows],
                    mode if mode in ("none", "insufficient") else cause,
                    seed,
                )


def diagnose(x):
    stage, rows = x
    if stage == 0:
        if any(r[2] is None for r in rows):
            return "insufficient"
        exposed = [r for r in rows if r[0] > 2.5]
        others = [r for r in rows if r[0] <= 2.5]
        if min(len(exposed), len(others)) < 3:
            return "insufficient"

        def effect(j):
            return mean(r[j] for r in exposed) - mean(r[j] for r in others)

        if effect(3) < 1.25:
            return "none"
        if effect(2) > 1.25:
            return "litho"
        return "etch" if effect(1) < -1 else "insufficient"
    cells = defaultdict(list)
    for a, b, y in rows:
        cells[(a > 0.85, b > 0.85)].append(y)
    if len(cells) != 4 or min(map(len, cells.values())) < 3:
        return "insufficient"
    p00, p01, p10, p11 = [mean(cells[a, b]) for a in range(2) for b in range(2)]
    if min(p11 - p01, p10 - p00) > 0.22:
        return "cvd" if stage == 1 else "etch3"
    if p11 - max(p10, p01, p00) > 0.24:
        return "cvd_cmp" if stage == 1 else "etch3_cvdB"
    return "none"


def score(truth, p):
    totals = Counter()
    hits = Counter()
    for truth_label, guess in strict_pairs(truth, p):
        require(
            guess
            in {
                "insufficient",
                "none",
                "etch",
                "litho",
                "cvd",
                "cvd_cmp",
                "etch3",
                "etch3_cvdB",
            }
        )
        totals[truth_label] += 1
        if truth_label == guess:
            hits[truth_label] += 1
    return dict(
        total=len(truth),
        hits=sum(hits.values()),
        by_truth={k: [hits[k], n] for k, n in totals.items()},
        false_attribution=sum(
            t in ("none", "insufficient") and g not in ("none", "insufficient")
            for t, g in zip(truth, p)
        ),
    )


def replay():
    events = list(cases())
    truth = [y for x, y, s in events]
    return dict(
        synthetic=True,
        mechanisms=3,
        events_digest=sha(encode(events)),
        controls={
            "abstain": score(truth, ["insufficient"] * len(events)),
            "single_stage": score(
                truth, [["litho", "cvd", "etch3"][x[0]] for x, y, s in events]
            ),
            "contrasts": score(truth, [diagnose(x) for x, y, s in events]),
        },
    )


if __name__ == "__main__":
    output(replay())

"""Post-hoc weighting sensitivity for the HBM2 public log. Never export identities."""

from itertools import combinations
from statistics import mean

from v11.core import output, read, require

from v13 import field_trial as t


def contrast(cases, left, right):
    """Each censored outcome must have the same realization for both forecasters."""
    lows, highs, observed = [], [], []
    for row, u, v in zip(cases, left, right, strict=True):
        y = row[-1]
        d = [(u - j) ** 2 - (v - j) ** 2 for j in ((0, 1) if y is None else (y,))]
        lows.append(min(d))
        highs.append(max(d))
        observed.append(None if y is None else d[0])
    return {
        "observed": round(t.macro(cases, observed)[0], 7),
        "all_windows_bounds": [round(t.macro(cases, q)[0], 7) for q in (lows, highs)],
    }


def sensitivity(cases, predictions):
    sites = sorted({g[0] for _, g, _, _, y in cases if y is not None})
    require(len(sites) >= 2)
    per_site = {}
    for key, values in predictions.items():
        if values is None:
            per_site[key] = None
            continue
        pairs = list(zip(cases, values, strict=True))
        scores = []
        for site in sites:
            sub, prob = zip(*[(r, v) for r, v in pairs if r[1][0] == site])
            scores.append(t.score(sub, prob)["brier"])
        per_site[key] = scores
    rows = {}
    for key, values in per_site.items():
        if values is None:
            rows[key] = None
            continue
        omit = [mean(values[:i] + values[i + 1 :]) for i in range(len(values))]
        rows[key] = {
            "leave_one_site_out_range": [round(min(omit), 7), round(max(omit), 7)],
            "better_than_laplace": sum(
                a < b for a, b in zip(values, per_site["laplace"], strict=True)
            ),
            "tied_with_laplace": sum(
                a == b for a, b in zip(values, per_site["laplace"], strict=True)
            ),
            "pooled": t.score(cases, predictions[key])["pooled_brier"],
        }
    return {
        "eligible_sites": len(sites),
        "left_minus_right": [
            {"left": u, "right": v, **contrast(cases, predictions[u], predictions[v])}
            for u, v in combinations(
                sorted(k for k, v in predictions.items() if v is not None), 2
            )
        ],
        "predictors": rows,
        "post_hoc": True,
        "refit": False,
        "rankable": False,
    }


def run():
    cases, _ = t.samples()
    base = [
        (1 + sum(y for _, y in row["train"])) / (len(row["train"]) + 2)
        for row in t.inputs(cases)
    ]
    return sensitivity(
        cases, {"laplace": base, **{m: v.get("votes") for m, v in read(t.RAW).items()}}
    )


if __name__ == "__main__":
    output(run())

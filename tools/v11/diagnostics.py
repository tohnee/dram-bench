"""Post-hoc sensitivity, explicitly outside the frozen pilot. No independent-point p-values."""

import random
from statistics import mean, median
from v11.core import R, read, output
from v11 import curves, wafer


def pair(ddr, hbm):
    # Deterministic matching by absolute bandwidth and read mix, never by response latency.
    edges = []
    for i, (x, a, _) in enumerate(ddr):
        for j, (y, b, _) in enumerate(hbm):
            if abs(x - y) <= 1 and abs(a - b) <= 0.02:
                edges.append((abs(x - y) + 50 * abs(a - b), i, j))
    left = set()
    right = set()
    matched = []
    for _, i, j in sorted(edges):
        if i not in left and j not in right:
            matched.append((i, j))
            left.add(i)
            right.add(j)
    return matched


def crossover():
    d, h = curves.table("DDR5"), curves.table("HBM2")
    results = {}
    for sku in sorted(d.keys() & h.keys()):

        def scale(rows, fam):
            return [(x * curves.GROUPS[fam][sku][1], a, t) for x, a, t in rows]

        left, right = scale(d[sku], "DDR5"), scale(h[sku], "HBM2")
        ix = pair(left, right)
        delta = [right[j][2] - left[i][2] for i, j in ix]
        results[sku] = dict(
            matched=len(ix),
            ddr_total=len(left),
            hbm_total=len(right),
            max_ddr_gbs=max(left[i][0] for i, j in ix),
            mean_hbm_minus_ddr_ns=mean(delta),
            median_hbm_minus_ddr_ns=median(delta),
            hbm_lower=sum(t < 0 for t in delta),
        )
    return results


def jackknife(model, ref):
    series = {}
    for fam in curves.GROUPS:
        m = model["by_platform"]
        r = ref["by_platform"]
        diff = {
            k: m[k]["all"]["mae_ns"] - r[k]["all"]["mae_ns"]
            for k in m
            if k.startswith(fam + "-")
        }
        omitted = {k: mean(t for j, t in diff.items() if k != j) for k in diff}
        series[fam] = dict(
            delta_ns=diff,
            wins=sum(t < 0 for t in diff.values()),
            drop_one_macro_ns=omitted,
            sign_stable=all(v * mean(diff.values()) > 0 for v in omitted.values()),
        )
    return series


def paired(y, p, q, draws=4000):
    # One test wafer per lot, resample pairs within each true class, conditional on training and class counts.
    classes = [[] for _ in wafer.CLASSES]
    wafer.score(y, p)
    wafer.score(y, q)
    for t, a, b in zip(y, p, q, strict=True):
        for i, j, k in zip(t, a, b, strict=True):
            classes[i].append(int(i == j) - int(i == k))
    rng = random.Random(1111)
    bootstrap = sorted(
        mean(sum(rng.choices(v, k=len(v))) / len(v) for v in classes)
        for _ in range(draws)
    )
    return dict(
        delta=mean(map(mean, classes)),
        draws=draws,
        percentile95=[bootstrap[draws // 40], bootstrap[draws - 1 - draws // 40]],
        support=[len(c) for c in classes],
        conditional_on="selected unique lots and fixed training examples",
    )


def replay():
    models = read(R / "pilot.json")["providers"]["OpenAI"]
    x, y, controls, a = wafer.prepare()
    return dict(
        post_hoc=True,
        matched=crossover(),
        platforms=jackknife(
            models["curves"]["metrics"],
            read(R / "curves.json")["controls"]["platform_knn"],
        ),
        wafer_vs_nearest=paired(y, models["wafer"]["predictions"], controls["nearest"]),
    )


if __name__ == "__main__":
    output(replay())

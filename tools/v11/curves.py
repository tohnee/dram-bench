"""Replay measured BSC Mess curves with entire CPU models held out. Do not expose other folds."""

import csv, math, collections
from statistics import mean, median
from v11.core import V, require, output, bounded, strict_pairs, sha, encode

# Path, nominal scale GB/s. Never normalize by the held-out measured peak.
GROUPS = {
    "DDR5": {
        "9462": ("Jülich/Intel-Xeon-Max-9462/DDR5", 307.2),
        "9480": ("MN5/MN5-HBM/DDR5", 307.2),
        "8460Y+": ("MN5/MN5-ACC/CPU", 307.2),
        "8568CXL": ("Intel-EMR/DDR/prefetch-on", 307.2),
        "6980P": ("Intel-GNR/RDIMMS/AVX2", 614.4),
    },
    "HBM2": {
        "9462": ("Jülich/Intel-Xeon-Max-9462/HBM", 1638.4),
        "9480": ("MN5/MN5-HBM/HBM", 1638.4),
        "A64FX": ("Fugaku/sve", 1024.0),
    },
}


def table(family):
    by = {}
    for sku, (rel, nominal) in GROUPS[family].items():
        parent = V / "mess/Systems/HPC" / rel
        spec = (parent / "README.md").read_text()
        require(family in spec and sku in spec)
        rows = []
        with (parent / "processed/memory_curves.csv").open() as stream:
            for row in csv.DictReader(stream):
                mix, bw, delay = (
                    float(row[k])
                    for k in [
                        "rd_percentage_actual_mean",
                        "bandwidth_mean",
                        "latency_mean",
                    ]
                )
                require(
                    0 <= mix <= 1.00001
                    and 0 <= bw
                    and 0 < delay
                    and all(map(math.isfinite, (mix, bw, delay)))
                )
                rows.append([round(bw / nominal, 6), round(mix, 6), round(delay, 5)])
        by[sku] = rows
    return by


def compact(rows):
    bins = collections.defaultdict(list)
    for load, mix, t in rows:
        bins[int(10 * load), int(5 * mix)].append([load, mix, t])
    return [
        [round(median(z), 6) for z in zip(*group)] for k, group in sorted(bins.items())
    ]


def split(by, held):
    require(held in by and len(by) > 1)
    return [compact(rows) for k, rows in by.items() if k != held], by[held]


def prepare():
    xs = []
    ys = []
    null = []
    nn = []
    audit = {}
    for fam in GROUPS:
        by = table(fam)
        for sku in by:
            train, full = split(by, sku)
            tag = fam + "-" + sku
            scale = GROUPS[fam][sku][1]
            high = sorted(q[0] for q in full)[math.floor(0.8 * len(full))]
            ceiling = max(a[0] for key, rows in by.items() if key != sku for a in rows)
            audit[tag] = dict(
                n=len(full),
                source_platforms=sorted(set(by) - {sku}),
                nominal=scale,
                max_observed_gbs=round(max(r[0] for r in full) * scale, 2),
                high_load_cut=high,
                target_digest=sha(encode(full)),
                training_cells=list(map(len, train)),
            )
            constant = median(median(x[2] for x in row) for row in train)

            def near(v):
                return median(
                    min(
                        platform,
                        key=lambda z: (z[0] - v[0]) ** 2 + 0.25 * (z[1] - v[1]) ** 2,
                    )[2]
                    for platform in train
                )

            for i in range(0, len(full), 80):
                batch = full[i : i + 80]
                xs.append(dict(family=fam, train=train, query=[q[:2] for q in batch]))
                ys.append([tag, [[q[2], q[0] >= high, q[0] > ceiling] for q in batch]])
                nn.append([near(q) for q in batch])
                null.append([constant] * len(batch))
    return xs, ys, dict(constant=null, platform_knn=nn), audit


def score(y, p):
    records = collections.defaultdict(list)
    for (tag, truth), pred in strict_pairs(y, p):
        for (t, high, beyond), v in strict_pairs(truth, pred):
            require(bounded(v, 0.01, 1000000))
            records[tag].append([abs(t - v), abs(t - v) / t, high, beyond, t - v])

    def stats(rows):
        if not rows:
            return None
        err = sorted(a[0] for a in rows)
        return dict(
            n=len(rows),
            mae_ns=mean(err),
            mape=mean(t[1] for t in rows),
            p95_abs_ns=err[math.ceil(0.95 * len(err)) - 1],
            under_by_20pct=sum(t[4] > 0 and t[1] > 0.20 for t in rows),
        )

    per = {
        k: dict(
            all=stats(v),
            high=stats([r for r in v if r[2]]),
            beyond=stats([r for r in v if r[3]]),
        )
        for k, v in records.items()
    }
    families = {
        f: {
            part: mean(
                g[part]["mae_ns"] for k, g in per.items() if k.startswith(f + "-")
            )
            for part in ("all", "high")
        }
        for f in GROUPS
    }
    return dict(by_platform=per, macro_mae_ns=families)


def replay():
    x, y, c, a = prepare()
    return dict(
        processed_measurements=sum(r["n"] for r in a.values()),
        sku_count=len(set().union(*(x.keys() for x in GROUPS.values()))),
        folds=a,
        controls={k: score(y, p) for k, p in c.items()},
        unit="system latency ns, device failures not measured",
    )


if __name__ == "__main__":
    output(replay())

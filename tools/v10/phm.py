"""Read PHM2018 train streams once. No test labels, TTF fields, post-event features or path extraction."""

import csv, json, tarfile, shutil, tempfile, re
from pathlib import Path
from v10.core import V, require, digest, output
from v10.phm_source import ARCHIVE

CHUNK = 3600
SENSORS = [
    "FLOWCOOLFLOWRATE",
    "FLOWCOOLPRESSURE",
    "IONGAUGEPRESSURE",
    "ETCHBEAMCURRENT",
]
DIR = V / "histories"
LOCK = "40027e4fdb30cc9f06c2d888d1ac2716cd32376a20b5972c4ff1bbcf4f47b656"


def reduce_csv(path, tool):
    import pyarrow.csv as ac
    import numpy as np
    import pandas as pd

    tab = ac.read_csv(
        path,
        read_options=ac.ReadOptions(block_size=4 * 1024**2),
        convert_options=ac.ConvertOptions(include_columns=["time", "Tool", *SENSORS]),
    )
    df = tab.to_pandas()
    require(
        {str(t).replace("_", "") for t in df["Tool"].unique()}
        == {tool.replace("_", "")}
    )
    group = df["time"] // CHUNK
    summary = df.groupby(group)[SENSORS].agg(["mean", "std", "min", "max"])
    summary.columns = ["_".join(c) for c in summary.columns]
    summary["records"] = df.groupby(group).size()
    summary["last"] = df["time"].groupby(group).max()
    summary.index = (summary.index + 1) * CHUNK
    require((summary["last"] < summary.index).all())
    summary.to_csv(DIR / (tool + ".csv"), index_label="cut", float_format="%.9g")
    return len(df), len(summary)


def build():
    require(digest(ARCHIVE) == LOCK)
    DIR.mkdir(exist_ok=True, parents=True)
    files = {}
    with (
        tarfile.open(ARCHIVE, "r|gz", bufsize=2**20) as archive,
        tempfile.TemporaryDirectory(dir=V) as tmp,
    ):
        for f in archive:
            if not f.isfile():
                continue
            sensor = re.fullmatch(
                r"phm_data_challenge_2018/train/(\d\d_M0[12])_DC_train.csv", f.name
            )
            failure = re.fullmatch(
                r"phm_data_challenge_2018/train/train_faults/(\d\d_M0[12])_train_fault_data.csv",
                f.name,
            )
            if failure:
                (DIR / (failure[1] + ".faults")).write_bytes(
                    archive.extractfile(f).read()
                )
            if sensor:
                p = Path(tmp) / "sensor.csv"
                with p.open("wb") as out:
                    shutil.copyfileobj(archive.extractfile(f), out, length=2**20)
                files[sensor[1]] = reduce_csv(p, sensor[1])
                print(sensor[1], files[sensor[1]], flush=True)
                p.unlink()
    require(len(files) == 20 and {f.stem for f in DIR.glob("*.faults")} == set(files))
    (DIR / "rows.json").write_text(json.dumps(files, sort_keys=True))


# Integer units follow the archive. No assertion about calendar or site.
DAY = 24 * CHUNK
BOUND = 350 * DAY
END = 450 * DAY


def samples():
    from collections import Counter, defaultdict
    from statistics import mean
    import math

    counts = read_rows()
    audit = Counter(sensor_rows=sum(a[0] for a in counts.values()))
    rows = []
    for tool in sorted(counts):
        train = int(tool[:2]) <= 7
        by = defaultdict(list)
        with (DIR / (tool + ".csv")).open() as f:
            for a in csv.DictReader(f):
                t = int(a["cut"])
                require(int(a["last"]) < t and t % CHUNK == 0)
                by[(t - 1) // DAY].append(a)
        require(max(by) >= (349 if train else 449))
        faults = defaultdict(set)
        with (DIR / (tool + ".faults")).open() as f:
            for e in csv.DictReader(f):
                require(e["Tool"] == tool.replace("_", ""))
                audit["alarm_rows"] += 1
                faults[int(e["time"])].add(e["fault_name"].split(" [")[0].strip())
        audit["distinct_tool_timestamps"] += len(faults)
        alarms = defaultdict(list)
        for t, modes in faults.items():
            alarms[t // DAY].extend(modes)
        for day in range(50, 350) if train else range(351, 450):
            recent = by[day - 1]
            # Past-only eligibility. Never select a row because a future alarm was observed.
            if len(recent) < 6:
                audit["ineligible_train" if train else "ineligible_test"] += 1
                continue
            require(all((day - 1) * DAY < int(a["cut"]) <= day * DAY for a in recent))
            features = [len(recent), sum(int(a["records"]) for a in recent)]
            for sensor in SENSORS:
                for stat, fn in [
                    ("mean", mean),
                    ("std", mean),
                    ("min", min),
                    ("max", max),
                ]:
                    col = [
                        float(a[sensor + "_" + stat])
                        for a in recent
                        if a[sensor + "_" + stat]
                    ]
                    require(col and all(math.isfinite(z) for z in col))
                    features.append(round(fn(col), 5))
            rows.append((train, tool, day, features, sorted(set(alarms[day]))))
    return rows, dict(audit)


def read_rows():
    counts = json.loads((DIR / "rows.json").read_text())
    require(set(counts) == {f"{i:02}_M0{j}" for i in range(1, 11) for j in (1, 2)})
    return counts


def prepare():
    from v10.core import sha, encode
    from statistics import mean

    rows, _ = samples()
    # Deterministic, evenly sampled per outcome for a bounded classifier. Never resample test.
    subset = []
    for label in (0, 1):
        pool = sorted(
            (r for r in rows if r[0] and bool(r[-1]) == label),
            key=lambda r: sha(encode(r[1:3])),
        )
        subset.extend(pool[:120])
    require(len(subset) == 240)
    train = [[r[3], int(bool(r[4]))] for r in sorted(subset, key=lambda r: r[1:3])]
    test = [r for r in rows if not r[0]]
    xs = []
    ys = []
    centers = []
    for i in range(0, len(test), 24):
        query = [r[3] for r in test[i : i + 24]]
        xs.append(dict(train=train, query=query))
        ys.append([[r[1], r[2], r[4]] for r in test[i : i + 24]])
    for j in (0, 1):
        centers.append([mean(col) for col in zip(*(v for v, z in train if z == j))])
    scale = [max(1e-8, max(col) - min(col)) for col in zip(*(v for v, z in train))]

    def margin(v):
        a, b = [
            sum(((z - u) / s) ** 2 for z, u, s in zip(v, c, scale)) for c in centers
        ]
        return a / (a + b) if a + b else 0.5

    return (
        xs,
        ys,
        dict(
            constant=[[0] * len(x["query"]) for x in xs],
            centroid=[[margin(v) for v in x["query"]] for x in xs],
        ),
    )


def score(y, p):
    from v9.fab import risk
    from v10.core import bounded, strict_pairs

    rows = []
    for g, v in strict_pairs(y, p):
        for (tool, day, modes), q in strict_pairs(g, v):
            require(bounded(q, 0, 1))
            rows.append((tool, day, modes, q))

    def metrics(group, mode=None):
        b = [int(bool(m) if mode is None else mode in m) for t, d, m, q in group]
        return dict(
            n=len(b),
            **(
                risk(b, [q for t, d, m, q in group])
                if sum(b)
                else dict(ap=None, positives=0, recall_at_budget=None)
            ),
        )

    return dict(
        all_modes=metrics(rows),
        by_tool={
            z: metrics([r for r in rows if r[0] == z])
            for z in sorted({r[0] for r in rows})
        },
        by_mode={
            z: metrics(rows, z) for z in sorted({k for _, _, m, _ in rows for k in m})
        },
    )


if __name__ == "__main__":
    import sys

    if "--build" in sys.argv:
        build()
    else:
        rows, audit = samples()
        xs, y, c = prepare()
        output(
            dict(
                audit=audit,
                training_windows=sum(a[0] for a in rows),
                train_sample=240,
                controls={k: score(y, v) for k, v in c.items()},
                benchmark="PHM2018 adapted, train portion only",
                cut=BOUND,
                end=END,
            )
        )

"""Public-foundry inverter characterization and SECOM yield analytics."""

import datetime
import functools
import itertools
import json
import math
import os
import random
import re
import statistics
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

import box
from assets import LOCK, valid
from export import root

SKY = "scripts/skypr.tar.gz"


def sweep():
    rec = next(
        x
        for x in json.loads((root / "data/v2/sources.json").read_text())
        if x["path"] == SKY
    )
    src = Path(os.environ.get("BENCH_VAULT", root / "vault/v2")) / SKY
    if not valid(src, rec):
        raise ValueError("fetch SKY130 primitive archive")
    with tempfile.TemporaryDirectory() as d:
        with tarfile.open(src) as z:
            z.extractall(
                d,
                filter="data",
                members=[
                    m
                    for m in z
                    if m.isfile()
                    and m.name.endswith(".spice")
                    and any(
                        part in m.name
                        for part in (
                            "/models/parameters/lod.spice",
                            "/cells/pfet_01v8/",
                            "/cells/nfet_01v8/",
                        )
                    )
                ],
            )
        data = []
        for corner, temp, vdd in [("tt", 25, 1.8), ("ff", -20, 1.95), ("ss", 85, 1.62)]:
            for cap, width in itertools.product(
                (6, 14, 28, 45), (0.65, 1, 1.5, 2, 2.5, 3, 4, 5)
            ):
                cir = f"""Inverter
.option scale=1u
.include "/work/models/parameters/lod.spice"
.param mc_mm_switch=0 mc_pr_switch=0
.include "/work/cells/nfet_01v8/sky130_fd_pr__nfet_01v8__mismatch.corner.spice"
.include "/work/cells/nfet_01v8/sky130_fd_pr__nfet_01v8__{corner}.corner.spice"
.include "/work/cells/pfet_01v8/sky130_fd_pr__pfet_01v8__mismatch.corner.spice"
.include "/work/cells/pfet_01v8/sky130_fd_pr__pfet_01v8__{corner}.corner.spice"
.temp {temp}
VDD vdd 0 {vdd}
Vin in 0 pulse(0 {vdd} 1n 50p 50p 5n 10n)
X1 out in 0 0 sky130_fd_pr__nfet_01v8 L=0.15 W=1
X2 out in vdd vdd sky130_fd_pr__pfet_01v8 L=0.15 W={width}
C out 0 {cap}f
.tran 1p 10n
.meas tran tf trig v(in) val={vdd / 2} rise=1 targ v(out) val={vdd / 2} fall=1
.meas tran tr trig v(in) val={vdd / 2} fall=1 targ v(out) val={vdd / 2} rise=1
.end
"""
                r = box.run(["ngspice", "-n", "-b"], next(Path(d).iterdir()), stdin=cir)
                nums = {
                    k: round(float(v) * 1e12, 2)
                    for k, v in re.findall(r"(?m)^(tr|tf)\s*=\s*([.\de+-]+)", r.stdout)
                }
                if r.returncode or set(nums) != {"tf", "tr"} or min(nums.values()) <= 0:
                    raise RuntimeError(r.stderr[:410])
                data.append(
                    dict(
                        corner=corner, temp=temp, vdd=vdd, cap=cap, width=width, **nums
                    )
                )
    return data


def tasks():
    data = json.loads((root / "results/v2/sky130.json").read_text())
    out = []
    for cap in (6, 14, 28, 45):
        table = {}
        for d in data:
            if d["cap"] == cap:
                table.setdefault(d["width"], []).extend([d["tf"], d["tr"]])
        rows = list(table.items())
        assert len(rows) == 8 and all(len(v) == 6 for _, v in rows)
        head = f"Measured SKY130 1.8V inverter simulation. Load={cap}fF, fixed nMOS. Each row is [pMOS width in um,TT fall,TT rise,FF fall,FF rise,SS fall,SS rise] propagation delays in ps. {json.dumps([[w, *v] for w, v in rows], separators=(',', ':'))} "
        for i in range(2):
            if i == 0:
                rule = "Minimize the worst absolute difference between rise and fall within any corner."
                gold = min(
                    rows,
                    key=lambda t: (
                        max(abs(a - b) for a, b in zip(t[1][::2], t[1][1::2])),
                        t[0],
                    ),
                )[0]
            else:
                limit = math.ceil(min(max(v) for w, v in rows) * 1.15)
                rule = f"Zero exceptions allowed across corners. Find the minimum width for which all six delays are at most {limit} ps."
                gold = min(w for w, v in rows if max(v) <= limit)
            out.append(
                dict(
                    id=f"INV-{cap:02}-{i}",
                    track="eda",
                    group="SKY130",
                    family="inverter",
                    critical=False,
                    prompt=head
                    + rule
                    + " Choose the narrower device for ties. Return only a single numeric width in um.",
                    gold=gold,
                )
            )
    head = "SQLite table s(rid INTEGER PRIMARY KEY, ts TEXT, fail INTEGER, a REAL, b REAL, c REAL). rid is a row number starting at 1. ts is ISO YYYY-MM-DD HH:MM:SS, fail=1 for bad wafers else 0, measured values a,b,c can be NULL. Return one single-line SQLite SELECT (no WITH, comments or semicolon), no aliases required. Output only the requested columns in order. "
    requests = [
        "By UTC-style calendar month (YYYY-MM), report month, row count, and failure percentage (0 to 100) over rows with non-NULL a and b. Sort by month ascending.",
        "Per day (YYYY-MM-DD) with >=12 rows, output day, failure count and fraction failing (0 to 1). Return the top 5 by fraction descending then earliest day.",
        "Find the 4 worst runs of consecutive fail=1 in (ts,rid) order, gaps in time irrelevant. Return rid of the first row of each run, run length. Order longest first then first rid ascending. Use nested SELECTs if needed.",
        "For each fail class return fail, count of missing c, median of non-NULL c (mean of middle two for even count). Sort ascending by fail.",
        "Order all rows by ts,rid. For each trailing window of exactly 25 rows ending at current row, count failures. Return the first 6 ending rids and their counts where count >=3. Sort chronologically with rid tie-break.",
        "Split by rid into 3 groups: rid <=500, 501..1000, >1000. For each return group number (1..3), fraction with any missing a,b,c and count with fail=1 AND all three readings present. Order by group.",
        "For each day having at least two non-NULL a readings, compute mean(a) and population variance of non-NULL a. Return day YYYY-MM-DD, mean, population variance for the 6 highest variances, descending, then day ascending.",
        "For every failing row compare its non-NULL b to the previous passing row's b in ts,rid order. Only consider passing rows with non-NULL b. Skip if no such row. Return 6 rows with largest absolute difference, columns failing rid, prior passing rid, ABS difference. Break ties on failing rid ascending. Round difference to 5 decimals before ranking and returning.",
    ]
    for i, q in enumerate(requests):
        out.append(
            dict(
                id=f"FAB-{i + 1:02}",
                track="semi",
                group="SECOM",
                family="secom",
                critical=False,
                prompt=head + q,
                k=i,
            )
        )
    return out


@functools.cache
def datasets():
    path = root / "vendor/secom.zip"
    if not valid(path, next(x for x in LOCK if x["key"] == "uci/secom")["files"][0]):
        raise ValueError("bad SECOM")
    with zipfile.ZipFile(path) as z:
        labels = z.read("secom_labels.data").decode().splitlines()
        lines = z.read("secom.data").decode().splitlines()
    rows = []
    for i, (a, b) in enumerate(zip(lines, labels, strict=True), 1):
        text = a.split()
        fail, t = b.split(" ", 1)
        stamp = datetime.datetime.strptime(
            t.strip().strip('"'), "%d/%m/%Y %H:%M:%S"
        ).isoformat(" ")
        vals = [
            None if s.lower() == "nan" else float(s)
            for s in (text[0], text[1], text[4])
        ]
        rows.append((i, stamp, int(fail == "1"), *vals))
    assert len(rows) == 1567 and sum(x[2] for x in rows) == 104
    rng = random.Random(3312)
    return [
        rows,
        [x for x in rows if x[0] % 4 != 1],
        [
            (
                i,
                t,
                f,
                a if rng.random() > 0.19 else None,
                b if rng.random() > 0.16 else None,
                c if rng.random() > 0.1 else None,
            )
            for i, t, f, a, b, c in rows
        ],
    ]


def oracle(k, data):
    rows = sorted(data, key=lambda t: (t[1], t[0]))

    def group(f):
        return [
            (key, list(x)) for key, x in itertools.groupby(sorted(rows, key=f), key=f)
        ]

    def bad(t):
        return sum(x[2] for x in t)

    if k == 0:
        return [
            (m, len(w), 100 * bad(w) / len(w))
            for m, y in group(lambda t: t[1][:7])
            if (w := [x for x in y if None not in x[3:5]])
        ]
    if k == 1:
        return sorted(
            [
                (d, bad(y), bad(y) / len(y))
                for d, y in group(lambda t: t[1][:10])
                if len(y) >= 12
            ],
            key=lambda t: (-t[2], t[0]),
        )[:5]
    if k == 2:
        runs = [list(g) for f, g in itertools.groupby(rows, key=lambda t: t[2]) if f]
        return sorted([(g[0][0], len(g)) for g in runs], key=lambda t: (-t[1], t[0]))[
            :4
        ]
    if k == 3:
        return [
            (
                f,
                sum(x[5] is None for x in y),
                statistics.median(x[5] for x in y if x[5] is not None),
            )
            for f, y in group(lambda t: t[2])
        ]
    if k == 4:
        return [
            (rows[i][0], a)
            for i in range(24, len(rows))
            if (a := bad(rows[i - 24 : i + 1])) >= 3
        ][:6]
    if k == 5:
        return [
            (
                g,
                sum(None in x[3:] for x in y) / len(y),
                bad([x for x in y if None not in x[3:]]),
            )
            for g, y in group(lambda t: 1 + (t[0] - 1) // 500 if t[0] <= 1000 else 3)
        ]
    if k == 6:
        return sorted(
            [
                (d, statistics.mean(v), statistics.pvariance(v))
                for d, y in group(lambda t: t[1][:10])
                if len(v := [x[3] for x in y if x[3] is not None]) > 1
            ],
            key=lambda t: (-t[2], t[0]),
        )[:6]
    prev = None
    out = []
    for x in rows:
        if x[4] is None:
            continue
        if not x[2]:
            prev = x
        elif prev:
            out.append((x[0], prev[0], round(abs(x[4] - prev[4]), 5)))
    return sorted(out, key=lambda t: (-t[2], t[0]))[:6]


def check(t, source):
    if t["group"] == "SKY130":
        try:
            ok = float(source) == t["gold"]
        except ValueError:
            ok = False
        return dict(state="pass" if ok else "wrong")
    if (
        not re.match(r"^SELECT\b", source, re.I)
        or re.search(r"(--|/\*|;|\n)", source)
        or len(source) > 4000
    ):
        return dict(state="format")
    try:
        r = box.run(
            ["python3", "-IS", "/opt/sql.py"],
            stdin=json.dumps([source, datasets()]),
            mounts=[(root / "tools/sql_worker.py", "/opt/sql.py")],
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        return dict(state="timeout")
    if r.returncode:
        return dict(state="runtime")
    answer = json.loads(r.stdout)
    if type(answer) != list:
        return dict(state="invalid")

    def eq(x, y):
        if type(x) in (int, float) and type(y) in (int, float):
            return math.isclose(x, y, abs_tol=1e-7, rel_tol=1e-7)
        return x == y

    checks = []
    for rows, got in zip(datasets(), answer, strict=True):
        exp = oracle(t["k"], rows)
        checks.append(
            len(got) == len(exp)
            and all(
                len(a) == len(b) and all(eq(x, y) for x, y in zip(a, b))
                for a, b in zip(got, exp)
            )
        )
    return dict(state="pass" if all(checks) else "mismatch", fixtures=checks)


if __name__ == "__main__":
    print(json.dumps(sweep(), indent=1))

"""Inputs for an out-of-source transfer trial. The host packet is only opened by the custodian."""

import csv
import io
import json
import math
import tarfile
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from v8.evidence import unpack
from v9.assets import check, fetch
from v11.core import digest, encode, read, require, sha

from v14.capture import LOADS, SIZES, SLOWDOWN, STRIDES, C

D = Path("data/v14")
V = Path("vault/v14")
R = Path("results/v14")
ASSETS = D / "primary-assets.json"
MESS = next(r for r in read("data/v11/assets.json") if r["id"] == "X28")
TAR = Path("vault/v11/mess.tgz")
SETS = {
    "9462-DDR5": "Jülich/Intel-Xeon-Max-9462/DDR5",
    "9462-HBM2": "Jülich/Intel-Xeon-Max-9462/HBM",
    "6980P-DDR5": "Intel-GNR/RDIMMS/AVX2",
    "A64FX-HBM2": "Fugaku/sve",
    "H100": "MN5/MN5-ACC/GPU",
}


def assets():
    fetch(TAR, MESS)
    for k, item in read(ASSETS).items():
        fetch(V / k, item)


def src(k):
    p = V / k
    check(p, read(ASSETS)[k])
    return p


def live(root):
    info = read(root / "capture.json")
    require(
        info["runner"] == digest(Path("tools/v14/capture.py"))
        and info["source"] == digest(C)
    )
    data = unpack(root / "traffic.bin", root / "traffic.key", info["traffic"])
    rows = json.loads(data["rows.json"])
    require(len(rows) == 48)
    seen = set()
    result = []
    for item in rows:
        n, j, w, t = (item[k] for k in ("mib", "stride", "workers", "ratio"))
        require(n in SIZES and j in STRIDES and w in LOADS and t in SLOWDOWN)
        key = n, j, t
        require(key not in seen)
        seen.add(key)
        by = defaultdict(list)
        for (k, _), (ns, faults, laps) in zip(
            item["runs"], item["observed"], strict=True
        ):
            require(ns > 0 and faults >= 0 and laps >= k and (k > 0 or laps == 0))
            by[k].append([ns, faults])
        require(
            sorted(by) == [0, 1, w] and [len(by[k]) for k in (0, 1, w)] == [3, 3, 5]
        )
        limit = median(a for a, _ in by[0]) * t
        late = sum(ns > limit for ns, _ in by[w])
        failures = sum(f for obs in by.values() for _, f in obs)
        result.append(
            {
                "x": {
                    "mib": n,
                    "stride": j,
                    "workers": w,
                    "factor": t,
                    "solo": by[0],
                    "one": by[1],
                },
                "group": "host",
                "y": [int(late >= 2 or failures > 0)],
                "late": late,
                "corrupt": int(failures > 0),
            }
        )
    return result


def worst(block):
    order = sorted(range(len(block)), key=lambda i: (-block[i][-1], i))
    return [int(i in order[:8]) for i in range(len(block))]


def module(path):
    # The author logs positive cells only. Use the maximum recorded count across the two patterns.
    seen = set()
    cells = {}
    counts = defaultdict(int)
    with path.open() as f:
        for a in csv.DictReader(f):
            if a["Temp"] != "90" or int(a["tWAIT"]) > 64:
                continue
            j, t = int(a["Row"]), int(a["tWAIT"])
            key = j, t, a["Pattern"]
            require(
                key not in seen
                and key[-1] in ("FFFFFFFF", "00000000")
                and 0 <= j < 2048
            )
            seen.add(key)
            value = int(a["NumBitflips"])
            require(0 < value <= 65536)
            if (j, t) not in cells:
                counts[t] += 1
            cells[j, t] = max(value, cells.get((j, t), value))
    require(counts == dict.fromkeys([4, 8, 16, 32, 64], 2048))
    return [[cells[j, t] for t in sorted(counts)] for j in range(2048)]


def retention():
    dev, test = {}, {}
    for k in sorted(read(ASSETS)):
        if not k.endswith("_retention.csv"):
            continue
        name = k[4:-14]
        grid = module(src(k))
        if name.startswith("hisasa"):
            dev[name] = grid
        else:
            test[name] = grid
    require(len(dev) == 4 and len(test) == 7)
    # Supply one calibration block per development source. No query module enters training.
    train = [a[:32] for a in dev.values()]
    rows = []
    for name, grid in test.items():
        for i in range(0, 2048, 32):
            block = grid[i : i + 32]
            rows.append(
                {
                    "x": {"train": train, "rows": [r[:4] for r in block]},
                    "group": name,
                    "y": worst(block),
                }
            )
    return rows


def histories(stream):
    curves = defaultdict(lambda: defaultdict(set))
    n = 0
    for r in csv.DictReader(stream):
        k = float(r["read_pct_rounded"])
        pause, b, l = [float(r[a]) for a in ("pause", "bandwidth_mean", "latency_mean")]
        require(
            k.is_integer()
            and all(math.isfinite(v) for v in (pause, b, l))
            and pause >= 0
            and b >= 0
            and l > 0
        )
        curves[int(k)][pause].add((b, l))
        n += 1
    out = []
    for k, group in sorted(curves.items()):
        if len(group) < 12:
            continue
        rows = [
            [j, mean(a for a, _ in v), mean(l for _, l in v)]
            for j, v in sorted(group.items(), reverse=True)
        ]
        normal = median(r[2] for r in rows[:3])
        known = [[p, round(b, 4), round(l / normal, 6)] for p, b, l in rows[:-3]]
        out.append((k, known, round(max(l / normal for _, _, l in rows[-3:]), 6)))
    return out, {"raw": n, "groups": len(curves), "complete": len(out)}


def curves():
    check(TAR, MESS)
    result = {}
    meta = {}
    with tarfile.open(TAR) as tar:
        names = tar.getnames()
        for key, path in SETS.items():
            (name,) = [
                s
                for s in names
                if s.endswith("/Systems/HPC/" + path + "/processed/memory_curves.csv")
            ]
            result[key], meta[key] = histories(
                io.StringIO(tar.extractfile(name).read().decode())
            )
    train = [
        [k, a[-4:], z]
        for name, group in result.items()
        if name.startswith("9462-")
        for k, a, z in group[::6]
    ]
    test = []
    for name, group in result.items():
        if name.startswith("9462-"):
            continue
        for i, (mix, a, z) in enumerate(group):
            cap = [3.5, 4.0, 4.5][i % 3]
            test.append(
                {
                    "x": {"mix": mix, "known": a, "limit": cap, "train": train},
                    "group": name,
                    "y": [int(z > cap)],
                }
            )
    return test, meta


def public():
    a, _ = curves()
    return {"curve": a, "row": retention()}


def commit(rows):
    return {
        k: {
            "n": len(v),
            "digest": sha(encode(v)),
            "decisions": sum(len(r["y"]) for r in v),
        }
        for k, v in rows.items()
    }


if __name__ == "__main__":
    assets()

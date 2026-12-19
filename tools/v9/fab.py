"""Rebuild public process data offline. Never pass wafer, file or run IDs to a candidate."""

import csv
import hashlib
import math
import statistics as st
import tarfile
from collections import defaultdict
from pathlib import Path

V = Path("vault/v9")


def key(x):
    return hashlib.sha256(repr(x).encode()).hexdigest()


def etch():
    rows = defaultdict(dict)
    with tarfile.open(V / "wafer.tar.gz") as tar:
        for f in tar:
            if not f.isfile() or not f.name.endswith(
                (".6", ".7", ".8", ".11", ".12", ".15")
            ):
                continue
            _, label, fn = f.name.split("/")
            name, channel = fn.split(".")
            run = int(name.split("_")[0])
            data = [
                float(line.split()[1]) for line in tar.extractfile(f) if line.strip()
            ]
            rows[(run, name, int(label == "abnormal"))][int(channel)] = [
                st.mean(data),
                st.pstdev(data),
                min(data),
                max(data),
                st.mean(abs(y - x) for x, y in zip(data, data[1:])),
                data[-1] - data[0],
            ]
    runs = sorted({r for r, n, l in rows})
    if len(rows) != 1194 or len(runs) != 104 or sum(k[2] for k in rows) != 127:
        raise ValueError("etch inventory")
    train, test = [], []
    for (r, n, y), channels in sorted(rows.items(), key=lambda t: key(t[0][1])):
        if sorted(channels) != [6, 7, 8, 11, 12, 15]:
            raise ValueError(n)
        x = [v for c in sorted(channels) for v in channels[c]]
        (train if r in runs[:70] else test).append((x, y, r))
    return (
        train,
        test,
        {
            "runs": [70, 34],
            "wafers": [len(train), len(test)],
            "abnormal": [sum(i[1] for i in split) for split in (train, test)],
        },
    )


COLS = "USAGE_OF_BACKING_FILM USAGE_OF_DRESSER USAGE_OF_POLISHING_TABLE USAGE_OF_DRESSER_TABLE USAGE_OF_MEMBRANE USAGE_OF_PRESSURIZED_SHEET PRESSURIZED_CHAMBER_PRESSURE RETAINER_RING_PRESSURE SLURRY_FLOW_LINE_A SLURRY_FLOW_LINE_B SLURRY_FLOW_LINE_C WAFER_ROTATION STAGE_ROTATION HEAD_ROTATION".split()


def cmp():
    groups = {}
    for split in ("training", "test", "validation"):
        (file,) = (V / "cmp").rglob(f"CMP-{split}-removalrate.csv")
        with file.open() as fh:
            values = list(csv.DictReader(fh))
        labels = {
            (r["WAFER_ID"], r["STAGE"]): float(r["AVG_REMOVAL_RATE"]) for r in values
        }
        if len(labels) != len(values):
            raise ValueError("duplicate wafer-stage")
        rows = defaultdict(list)
        for f in sorted((V / "cmp").rglob(f"CMP-{split}-[0-9]*.csv")):
            with f.open() as fh:
                for r in csv.DictReader(fh):
                    rows[r["WAFER_ID"], r["STAGE"]].append([float(r[c]) for c in COLS])
        if labels.keys() != rows.keys():
            raise ValueError(
                (
                    split,
                    len(rows),
                    len(labels),
                    len(labels.keys() - rows.keys()),
                    len(rows.keys() - labels.keys()),
                )
            )
        groups[split] = [
            (
                [int(k[1] == "B"), len(rows[k])]
                + [v for a in zip(*rows[k]) for v in (st.mean(a), max(a))],
                labels[k],
                k[0],
            )
            for k in sorted(labels, key=key)
        ]
    train, test, val = groups.values()
    ids = lambda g: set(x[2] for x in g)
    # Keep the labelled training set intact, exclude all cross-split IDs from evaluation.
    held = [x for x in test if x[2] not in ids(train) | ids(val)]
    info = {
        "raw_examples": list(map(len, groups.values())),
        "train_test_overlap": len(ids(train) & ids(test)),
        "val_test_overlap": len(ids(val) & ids(test)),
        "train_val_overlap": len(ids(train) & ids(val)),
        "held": len(held),
        "held_wafers": len(ids(held)),
    }
    info["stage_median_original"] = regression([x[1] for x in test], stage(train, test))
    info["stage_median_filtered"] = regression([x[1] for x in held], stage(train, held))
    return train, held, info


def stage(train, test):
    med = [st.median(y for x, y, g in train if x[0] == i) for i in range(2)]
    return [med[x[0]] for x, y, g in test]


def regression(y, p):
    errors = sorted(abs(a - b) for a, b in zip(y, p, strict=True))
    return dict(
        mae=st.mean(errors),
        mse=st.mean(a * a for a in errors),
        p95=errors[math.ceil(0.95 * len(y)) - 1],
    )


def risk(y, p):
    """Average precision with grouped ties, plus tied fractional recall at a fixed review budget."""
    groups = defaultdict(list)
    for target, pred in zip(y, p, strict=True):
        groups[pred].append(target)
    k = math.ceil(len(y) * 0.1)
    positives = sum(y)
    n = tp = ap = found = 0
    for s, group in sorted(groups.items(), reverse=True):
        d = sum(group)
        found += min(1, max(0, k - n) / len(group)) * d
        n += len(group)
        tp += d
        ap += d / positives * tp / n
    return dict(
        ap=ap, recall_at_budget=found / positives, budget=k, positives=positives
    )

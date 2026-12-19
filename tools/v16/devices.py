"""X05 and X23. Rotate whole suppliers, never treat repeated measurements as independent products."""

import tarfile
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from v4 import transfer as safari
from v10 import transfer as voltage
from v11.core import digest, output, read, require, sha

RESULT = Path("results/v16/devices.json")


def pattern(rows):
    require(
        len(rows) == len({r["label"] for r in rows})
        and {r["vendor"] for r in rows} == set("ABC")
    )
    result = {}
    for j, pat in enumerate(safari.PATS):
        scores = {}
        for v in "ABC":

            def split(r, j=j):
                return r["z"][:j] + r["z"][j + 1 :], r["z"][j]

            tr = [split(r) for r in rows if r["vendor"] != v]
            test = [split(r) for r in rows if r["vendor"] == v]
            residual = median(y - median(x) for x, y in tr)
            losses = defaultdict(list)
            for x, y in test:
                d = [sum(abs(a - b) for a, b in zip(x, t, strict=True)) for t, _ in tr]
                # Include all ties at the third neighbour. No fit to the held-out supplier.
                cut = sorted(d)[2]
                neighbours = [z for h, (_, z) in zip(d, tr, strict=True) if h <= cut]
                for name, q in {
                    "median_visible": median(x),
                    "residual": min(9.000001, max(0, median(x) + residual)),
                    "knn3": mean(neighbours),
                }.items():
                    losses[name].append(abs(q - y))
            scores[v] = {
                "modules": len(test),
                "mae": {k: mean(x) for k, x in losses.items()},
            }
        result[pat] = {
            "folds": scores,
            "macro": {
                k: mean(r["mae"][k] for r in scores.values())
                for k in scores["A"]["mae"]
            },
        }
    return result


def hot():
    # Verify the exact CSV, not just the tarball or an old extraction.
    a = next(r for r in read("data/v10/assets.json") if r["id"] == "X23")
    src = Path("vault/v10") / a["file"]
    require(digest(src) == a["sha256"])
    item = "characterization_results/retention_time_profile.csv"
    with tarfile.open(src) as t:
        found = [m for m in t if m.isfile() and m.name.endswith("/" + item)]
        require(
            len(found) == 1
            and sha(t.extractfile(found[0]).read())
            == digest(voltage.V / "voltage" / item)
        )
    xs, y, controls = voltage.prepare()
    legacy = read("results/v10/transfer.json")
    require(
        all(voltage.score(y, p) == legacy["controls"][k] for k, p in controls.items())
    )
    # A follow-up hazard after a zero cold screen; outcomes are empirical repeats, not individual dies.
    result = {}
    for vendor in "ABC":
        data = defaultdict(list)
        hot_events = total = positive = 0
        for row, (name, labels), naive in zip(
            xs, y, controls["condition_mean"], strict=True
        ):
            if name[0] != vendor:
                continue
            train = defaultdict(list)
            for x, q in row["train"]:
                if x[2] == 0:
                    train[tuple(x[:2])].append(q)
            for x, (q, m), base in zip(row["query"], labels, naive, strict=True):
                if x[2] != 0:
                    continue
                est = mean(train[tuple(x[:2])]) if train[tuple(x[:2])] else base
                data[name].append((q, m, base, est))
                total += m
                hot_events += round(q * m)
                positive += int(q > 0)
        folds = {}
        for key, idx in (
            ("all_cold_clear", None),
            ("condition", 2),
            ("cold_clear_condition", 3),
        ):
            per = []
            for obs in data.values():
                per.append(
                    mean(
                        r[0] * (1 - r[idx]) ** 2 + (1 - r[0]) * r[idx] ** 2
                        if idx is not None
                        else r[0]
                        for r in obs
                    )
                )
            folds[key] = {"macro_brier": mean(per), "worst_module": max(per)}
        result[vendor] = {
            "modules": len(data),
            "cells": sum(map(len, data.values())),
            "hot_positive_cells": positive,
            "runs": total,
            "hot_positive_runs": hot_events,
            "scores": folds,
        }
    return result


def combine():
    require(safari.latency.F.is_file())
    raw = safari.extract()
    require(raw == read(safari.DATA) and all(min(x["n"]) > 0 for x in raw["rows"]))
    return {
        "scope": "legacy devices, no fab lots or production inference",
        "X05": pattern(raw["rows"]),
        "X23": hot(),
    }


def verify():
    obj = read(RESULT)
    require(obj["X05"] == pattern(read(safari.DATA)["rows"]))
    for r in obj["X23"].values():
        require(
            0 < r["modules"] <= r["cells"] <= r["runs"]
            and 0 <= r["hot_positive_cells"] <= r["hot_positive_runs"] <= r["runs"]
        )
        require(
            all(
                0 <= m["macro_brier"] <= m["worst_module"] <= 1
                for m in r["scores"].values()
            )
        )
    return {
        k: sum(d[k] for d in obj["X23"].values())
        for k in ("modules", "cells", "hot_positive_cells", "runs", "hot_positive_runs")
    }


if __name__ == "__main__":
    output(combine())

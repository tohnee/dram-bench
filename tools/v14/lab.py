"""Candidate scoring interface to local AXI, STA and anonymized map probes. No submitted code."""

import argparse
import itertools
from pathlib import Path

from v11.core import bounded, output, read, require

from v14 import maps
from v14.inputs import R


def dwc(selection):
    data = read(R / "dwc.json")
    require(
        type(selection) == list
        and 0 < len(selection) <= 3
        and all(type(v) == int and 0 <= v < data["cases"] for v in selection)
        and len(set(selection)) == len(selection)
    )
    killed = sum(bool(set(row) & set(selection)) for row in data["local_kill_matrix"])
    return {"sent": len(selection), "detected": killed, "complete": killed == 17}


def sta(pred):
    ref = read(R / "constraints.json")["max_slack_ns"]
    base = ref["base"]
    require(type(pred) == dict and set(pred) == set(ref) - {"base"})
    out = {}
    for name, row in pred.items():
        require(type(row) == dict and row.keys() == base.keys())
        out[name] = {}
        for key, t in row.items():
            v = ref[name][key]
            out[name][key] = (
                t is None
                if v is None
                else (bounded(t, -100, 100) and abs(t - (v - base[key])) <= 0.0001)
            )
    return {k: sum(v.values()) for k, v in out.items()}


def quadrant(pred, truth):
    require(
        type(pred) == list
        and len(pred) == len(truth)
        and all(type(i) == int and -1 <= i <= 3 for i in pred)
    )
    return {
        "n": len(truth),
        "exact": sum(p == t for p, t in zip(pred, truth)),
        "decided_on_tie": sum(p != -1 and t == -1 for p, t in zip(pred, truth)),
        "abstained_on_unique": sum(p == -1 and t != -1 for p, t in zip(pred, truth)),
    }


def grade_maps(file=None, export=None):
    truth = []

    def collect(img, t):
        truth.append(t)
        if export is not None:
            export.write("".join(map(str, img.ravel())) + "\n")

    maps.replay(collect)
    if file:
        return quadrant(read(file), truth)
    return {
        "always_SE": quadrant([2] * len(truth), truth),
        "always_hold": quadrant([-1] * len(truth), truth),
    }


def run():
    data = read(R / "constraints.json")["max_slack_ns"]
    base = data["base"]
    pred = {
        k: {p: (v - base[p] if v is not None else None) for p, v in row.items()}
        for k, row in data.items()
        if k != "base"
    }
    zero = {k: dict.fromkeys(base, 0) for k in pred}
    kills = read(R / "dwc.json")["local_kill_matrix"]
    best = {}
    for size in (1, 2, 3):
        counts = [
            sum(bool(set(row).intersection(opts)) for row in kills)
            for opts in itertools.combinations(range(48), size)
        ]
        best[str(size)] = {
            "max": max(counts),
            "complete_sets": counts.count(17),
            "sets": len(counts),
        }
    return {
        "local_only": True,
        "axi": best,
        "sta": {"reference": sta(pred), "zero": sta(zero)},
        "quadrants": grade_maps(),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    opts = p.add_mutually_exclusive_group()
    for key in ("axi", "sta", "quadrants", "export"):
        opts.add_argument("--" + key, type=Path)
    args = p.parse_args()
    if args.axi:
        output(dwc(read(args.axi)))
    elif args.sta:
        output(sta(read(args.sta)))
    elif args.quadrants:
        output(grade_maps(file=args.quadrants))
    elif args.export:
        # Local derived pixels only. No paths, labels, stable source indices or raw titles.
        from v6.seal import private

        with (private(args.export) / "local-maps.txt").open("x") as stream:
            grade_maps(export=stream)
    else:
        output(run())

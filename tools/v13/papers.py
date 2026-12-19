"""Partial replay from printed, frozen evidence. Never reconstruct unpublished per-instance outcomes."""

import csv
import math
import re
from collections import defaultdict
from statistics import mean, median

from v11.core import output, require

from v13.assets import source


def paper(k):
    import pymupdf

    with pymupdf.open(source(k), filetype="pdf") as d:
        return " ".join(" ".join(p.get_text() for p in d).split()).replace("−", "-")


def budget(usage, tier):
    require(
        len(tier) == len(usage) == 4 and all(type(a) == int and a >= 0 for a in usage)
    )
    return all(b is None or a <= b for a, b in zip(usage, tier))


def closer(t):
    require(
        "Simulation calls 40 100 uncapped Synthesis/STA calls 10 25 60 Full PnR calls 3 8 20 Wall-clock limit 4 h 10 h 24 h"
        in t
    )
    tiers = [[40, 10, 3, 14400], [100, 25, 8, 36000], [None, 60, 20, 86400]]
    checks = 0
    for tier in tiers:
        a = [i if i is not None else 10**6 for i in tier]
        require(budget(a, tier))
        for j, b in enumerate(tier):
            v = a[:]
            v[j] += 1
            require(budget(v, tier) == (b is None))
            checks += 1
    runs = re.findall(r"(\S+) [\d,]+ \d+ (\d+\.\d+) m WNS ([+-]\d+\.\d+) ns", t)
    require(len(runs) == 3 and "zero route DRC violations" in t)
    pairs = re.findall(r"1\.000 \(2/2\) (\d+\.\d+) \((\d+)/17\)", t)
    require(
        len(pairs) == 2 and "0.000 (golden alarm)" in t and t.count("1.000 (2/2)") == 3
    )
    require(all(abs(float(x) - int(n) / 17) < 0.0001 for x, n in pairs))
    return {
        "tiers": tiers,
        "boundary_mutations": checks,
        "minutes": sum(float(r[1]) for r in runs),
        "drc_and_nonnegative_slack": [k for k, _, s in runs if float(s) >= 0],
        "repair_passes": 6,
        "verify_kills": [int(n) for x, n in pairs] + [None],
        "golden_alarms": 1,
        "full_trajectories": 0,
    }


def revisions(t):
    raw = t.split("Model Effort k=0 k=1 k=2 k=3 Best ")[1]
    rows = [
        list(map(float, a))
        for a in re.findall(
            r"(?:Low|Medium|High|Default|Max) (\d+\.\d+) (\d+\.\d+) (\d+\.\d+) (\d+\.\d+) (\d+\.\d+)",
            raw,
        )
    ]
    require(len(rows) > 22 and all(max(a[:4]) == a[4] for a in rows))
    require(
        len(rows) == 41 and len(re.findall(r"(?<!\S)\d+\.\d+", raw)) == len(rows) * 5
    )
    return {
        "configurations": len(rows),
        "improved": sum(r[3] > r[0] for r in rows),
        "regressed": sum(r[3] < r[0] for r in rows),
        "best_beats_final": sum(r[4] > r[3] for r in rows),
        "means_by_round": [round(mean(a), 4) for a in zip(*rows)],
        "new_model_answers": 0,
    }


def sdc(t):
    raw = t.split("SDCBench (22 tasks) SDCBench-X (140 tasks)")[1].split("SFT R1")[0]
    mat = [
        list(map(int, r.split()))
        for r in re.findall(r"(?<!\S)\d+(?: \d+){11}(?!\S)", raw)
    ]
    require(len(mat) == 11)
    out = []
    for group, n in enumerate([22, 140]):
        r = [a[6 * group : 6 * (group + 1)] for a in mat]
        require(all(0 <= a[i] <= a[i + 1] <= n for a in r for i in (0, 2, 4)))
        require(all(a[0] >= a[2] and a[1] >= a[3] for a in r))
        out.append(
            {
                "rows": len(r),
                "tasks": n,
                "load_minus_semantic_pass1": [a[0] - a[2] for a in r],
                "semantic_gain_at5": [a[3] - a[2] for a in r],
                "official_reexecuted": 0,
            }
        )
    return out


def compatible(n, pct):
    counts = [u for u in range(n + 1) if abs(100 * u / n - float(pct)) <= 0.0500001]
    require(len(counts) == 1)
    return counts[0]


def rca(t):
    rows = re.findall(
        r"(\d+\.\d+)% (\d+\.\d+)% (\d+\.\d+)% (\d+\.\d+)%",
        t.split("Table 1: Root-cause")[1].split("Figure 3: Tool")[0],
    )
    require(len(rows) == 6 and "L-3901 to L-3903" in t and "L-3907 to L-3909" in t)
    result = []
    for a, b, c, d in rows:
        all_tool, all_sensor = compatible(1000, a), compatible(1000, b)
        hit, found = compatible(182, c), compatible(182, d)
        e = 818 - all_tool + hit
        require(0 <= e <= 818 and e == 818 - all_sensor + found)
        result.append({"tool_hits": hit, "sensor_hits": found, "nominal_misses": e})
    return {
        "denominator": [818, 182],
        "nominal_only_accuracy": 0.818,
        "reconstructed": result,
        "individual_lot_records": 0,
    }


def tcad(t):
    points = re.findall(
        r" (\d+\.\d+) (\d+\.\d+) × 10-(\d+) (\d+\.\d+) × 10-(\d+) (\d+\.\d+)",
        t[t.index("Before opt.") :].split("Fig. 1.")[0],
    )
    require(len(points) == 5)
    rows = []
    for ss, a, b, c, d, cr in points:
        on = float(a) * 10 ** (-int(b))
        off = float(c) * 10 ** (-int(d))
        discr = math.log10(on / off)
        rows.append(
            {
                "log_ratio": round(discr, 5),
                "printed": float(cr),
                "threshold_met": float(ss) <= 72 and on >= 7.87e-4 and off <= 1e-8,
            }
        )
    # Independent 100 nm controls; a separate upstream benchmark, never pool with Table I.
    controls = defaultdict(list)
    with source("tcad.csv").open() as f:
        for r in csv.DictReader(f):
            y = int(r["first_feasible"] or 26)
            require(
                1 <= y <= 26
                and (y < 26) == (r["success"] == "true") == (float(r["best_loss"]) == 0)
                and y == int(r["penalized_calls"])
            )
            controls[r["method"]].append(y)
    require(len(controls) == 4 and all(len(v) == 3 for v in controls.values()))
    return {
        "rows": rows[:4],
        "threshold_row": rows[4],
        "adjacent_100nm": {
            k: {"success": sum(a < 26 for a in v), "penalized_median": median(v)}
            for k, v in controls.items()
        },
        "tcad_simulations": 0,
    }


def run():
    a, b = sdc(paper("B060"))
    return {
        "B006": closer(paper("B006")),
        "B049": revisions(paper("B049")),
        "B060": a,
        "B061": b,
        "B109": rca(paper("B109")),
        "B115": tcad(paper("B115")),
    }


if __name__ == "__main__":
    output(run())

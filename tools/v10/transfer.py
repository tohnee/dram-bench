"""Paired cold-to-hot measurements. Hold out all hot readings from one vendor together."""

import csv, math, random
from collections import defaultdict, Counter
from statistics import mean, median
from v10.core import V, read, encode, sha, require, bounded, strict_pairs, output


def paired():
    raw = V / "voltage/characterization_results/retention_time_profile.csv"
    by = defaultdict(list)
    audit = Counter()
    for a in csv.DictReader(raw.open()):
        audit["raw"] += 1
        part = a["dimm_name"]
        if not part:
            audit["no_id"] += 1
            continue
        require(part[0] == a["vendor"] and part[0] in "ABC")
        total = float(a["total_dimm_bit_err_count"])
        require(total == sum(float(a[f"bank{i}_bit_err_count"]) for i in range(8)))
        key = (part, float(a["vdd"]), int(float(a["refresh_interval(ms)"])))
        by[key, int(float(a["temperature(C)"]))].append(int(total > 0))
    data = defaultdict(list)
    for (k, t), v in sorted(by.items()):
        if (k, 90 - t) not in by:
            audit["unmatched_" + str(t)] += len(v)
        elif t == 70:
            cold = by[k, 20]
            audit.update(hot=len(v), cold=len(cold))
            data[k[0]].append(([k[1], k[2], mean(cold)], mean(v), len(v)))
    require(audit["raw"] == sum(n for k, n in audit.items() if k != "raw"))
    return data, dict(audit)


def prepare():
    data, _ = paired()
    inputs = []
    targets = []
    for vendor in "ABC":
        train = [[x, y] for k in sorted(data) if k[0] != vendor for x, y, n in data[k]]
        require(train)
        for k in sorted(data):
            if k[0] != vendor:
                continue
            inputs.append(dict(train=train, query=[x for x, y, n in data[k]]))
            targets.append([k, [[y, n] for x, y, n in data[k]]])
    group = []
    for row in inputs:
        pool = defaultdict(list)
        for x, y in row["train"]:
            pool[tuple(x[:2])].append(y)
        group.append([mean(pool[tuple(x[:2])]) for x in row["query"]])
    return (
        inputs,
        targets,
        dict(
            condition_mean=group,
            cold=[[x[2] for x in r["query"]] for r in inputs],
            zero=[[0] * len(r["query"]) for r in inputs],
        ),
    )


def score(y, p):
    per = {}
    sse = 0
    n = 0
    for (name, truth), pred in strict_pairs(y, p):
        err = []
        for (hot, m), q in strict_pairs(truth, pred):
            require(bounded(q, 0, 1))
            err.append(abs(hot - q))
            sse += m * (hot * (1 - q) ** 2 + (1 - hot) * q * q)
            n += m
        require(name not in per)
        per[name] = mean(err)
    by = {v: mean(e for k, e in per.items() if k.startswith(v)) for v in "ABC"}
    return dict(
        module_macro_mae=mean(per.values()),
        vendor_macro_mae=mean(by.values()),
        by_vendor=by,
        worst_module=max(per.values()),
        modules=len(per),
        cells=sum(len(q) for q in p),
        event_brier=sse / n,
        measured_runs=n,
        per_module=per,
    )


def named():
    # Pre-registered temporal extrapolation on the survey, no filling blank merged cells.
    rows = list(csv.reader((V / "cmu-dram-datasheet-survey-data.csv").open()))[3:]
    groups = defaultdict(list)
    for a in rows:
        if (
            a[4] not in ("DDR", "DDR2", "DDR3", "DDR4")
            or not a[1]
            or "*" in a[1]
            or not a[7]
            or not a[14]
        ):
            continue
        groups[(a[4], a[1])].append((int(a[7]), float(a[14]), int(a[5])))
    vals = {
        k: (v[0][0], median(x[1] for x in v), min(x[2] for x in v))
        for k, v in groups.items()
        if len({x[0] for x in v}) == 1
    }
    held = {k[1]: v for k, v in vals.items() if k[0] == "DDR4"}
    tr = {
        k[1]: v
        for k, v in vals.items()
        if k[0] != "DDR4" and v[2] < min(z[2] for z in held.values())
    }
    require(tr and held and not tr.keys() & held.keys())
    pred = {
        k: median(
            y
            for d, y, t in tr.values()
            if abs(math.log2(d / d0))
            == min(abs(math.log2(a / d0)) for a, b, c in tr.values())
        )
        for k, (d0, _, _) in held.items()
    }
    return dict(
        train=sorted(tr),
        target=held,
        nearest_density=pred,
        mae_ns=mean(abs(pred[k] - v[1]) for k, v in held.items()),
        target_values=len(set(v[1] for v in held.values())),
        rankable=False,
    )


if __name__ == "__main__":
    data, audit = paired()
    a, y, c = prepare()
    output(
        dict(
            measurements=audit,
            survey=named(),
            controls={k: score(y, v) for k, v in c.items()},
        )
    )

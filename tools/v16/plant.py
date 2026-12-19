"""Manufacturing evidence: native public replays, grouping and denominator checks."""

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, pstdev

from v9 import fab
from v10 import phm
from v11 import wafer
from v11.core import encode, output, read, require

from v16 import plant_source
from v16.plant_metrics import audit_queue, disjoint, queue

RESULT = Path("results/v16/plant.json")
LIMIT = "public_process_reanalysis_only"


def audit_replay(scores, reference):
    require(abs(scores["ap"] - reference["ap"]) < 1e-10)
    q = scores["review"]["10"]
    require(q["reviewed"] == reference["budget"])
    require(scores["positive"] == reference["positives"])
    require(abs(q["recall"] - reference["recall_at_budget"]) < 1e-10)


def etch_knn(train, test):
    """Scale by development only. Include every tie at the fifth neighbor."""
    cols = list(zip(*(x for x, y, r in train), strict=True))
    sd = [pstdev(z) or 1 for z in cols]

    def scale(x):
        return [a / b for a, b in zip(x, sd, strict=True)]

    points = [(scale(x), y) for x, y, _ in train]
    for query, _, _ in test:
        q = scale(query)
        distances = [(math.dist(q, x), y) for x, y in points]
        limit = sorted(d for d, y in distances)[4]
        yield mean(y for d, y in distances if d <= limit)


def grouped_by_run(rows):
    """One decision per homogeneous run. Never silently collapse mixed-label groups."""
    groups = defaultdict(list)
    for y, p, r in rows:
        groups[r].append((y, p))
    require(all(len({y for y, p in cells}) == 1 for cells in groups.values()))
    return [
        (cells[0][0], median(p for y, p in cells), r) for r, cells in groups.items()
    ]


def cmu():
    """Keep the old 70/34 run partition, same 256 examples as the old submitted comparator."""
    train, test, info = fab.etch()
    disjoint([r for x, y, r in train], [r for x, y, r in test])
    status = read("results/v9/pilot.json")["providers"]["OpenAI"]["etch"]["status"]
    archive = read("results/v9/diagnostic.json")["ms"]["250"]
    methods = {
        "prevalence": [mean(y for x, y, r in train[:256])] * len(test),
        "knn5": list(etch_knn(train[:256], test)),
        "posthoc_250ms": archive["predictions"],
    }
    rows = {
        k: [(y, p, r) for (x, y, r), p in zip(test, v, strict=True)]
        for k, v in methods.items()
    }
    ranking = {k: queue(v) for k, v in rows.items()}
    per_run = {k: queue(grouped_by_run(v)) for k, v in rows.items()}
    audit_replay(ranking["posthoc_250ms"], archive["metrics"])
    return {
        "partition": info,
        "development_examples": 256,
        "original_status": status,
        "ranking": ranking,
        "per_run": per_run,
    }


def profile(wafers, development, held):
    """Fit an offset template by coordinate, equal weighting for each historical lot."""
    disjoint(development, held)
    deviations = defaultdict(lambda: defaultdict(list))
    for lot in development:
        for obs, truth in wafers[lot]:
            base = median(obs.values())
            for pt, v in truth.items():
                deviations[pt][lot].append(v - base)
    fitted = {
        pt: median(median(q) for q in groups.values())
        for pt, groups in deviations.items()
    }
    errors = {"median": [], "inverse_distance_squared": [], "development_profile": []}
    for lot in held:
        per_lot = defaultdict(list)
        for visible, hidden in wafers[lot]:
            require(
                visible.keys().isdisjoint(hidden.keys())
                and fitted.keys() == hidden.keys()
            )
            center = median(visible.values())
            baseline = []
            spatial = []
            shifted = []
            for (x, y), v in hidden.items():
                baseline.append(abs(center - v))
                weights = [
                    (1 / ((i - x) ** 2 + (j - y) ** 2), q)
                    for (i, j), q in visible.items()
                ]
                pred = sum(w * q for w, q in weights) / sum(w for w, q in weights)
                spatial.append(abs(pred - v))
                shifted.append(abs(center + fitted[x, y] - v))
            per_lot["median"].append(mean(baseline))
            per_lot["inverse_distance_squared"].append(mean(spatial))
            per_lot["development_profile"].append(mean(shifted))
        for k, v in per_lot.items():
            errors[k].append(mean(v))
    return errors


def bosch():
    from v6.seal import digest
    from v7 import external

    public, gold = external.etch_cases()
    counts = defaultdict(dict)
    owner = {}
    with external.asset(external.ETCH).open() as f:
        for row in csv.DictReader(f):
            lot = int(row["lot_number"])
            key = row["experiment_key"]
            pt = int(row["X"]), int(row["Y"])
            require(owner.setdefault(key, lot) == lot and pt not in counts[key])
            counts[key][pt] = float(row["si_etch"])
    # Verify the measured 9/80 split against v7. Apply identical coordinate selection to development.
    visible = {tuple(t[:2]) for t in next(iter(public.values()))["visible"]}
    by = defaultdict(list)
    for key in sorted(counts):
        pts = counts[key]
        x = {p: pts[p] for p in sorted(visible)}
        y = {p: pts[p] for p in sorted(pts) if p not in visible}
        require(len(x) == 9 and len(y) == 80)
        if owner[key] > 7:
            k = digest(["etch", key])[:20]
            require(public[k]["visible"] == [[*p, v] for p, v in x.items()])
            require(
                public[k]["locations"] == [list(p) for p in y]
                and gold[k] == list(y.values())
            )
        by[owner[key]].append((x, y))
    require(set(by) == set(range(1, 11)))
    train = list(range(1, 8))
    test = [8, 9, 10]
    scores = profile(by, train, test)
    sizes = [len(by[j]) for j in test]
    table = {}
    for k, v in scores.items():
        table[k] = {
            "lot_mae": v,
            "lot_macro": mean(v),
            "pooled": sum(a * b for a, b in zip(v, sizes, strict=True)) / sum(sizes),
            "worst": max(v),
            "drop_one_lot": [mean(v[:i] + v[i + 1 :]) for i in range(len(v))],
        }
    for k in ("median", "inverse_distance_squared"):
        require(
            math.isclose(
                table[k]["pooled"], read("results/v7/etch.json")[k]["mae"], abs_tol=1e-9
            )
        )
    return {
        "development_lots": len(train),
        "development_wafers": sum(len(by[j]) for j in train),
        "held_sizes": sizes,
        "mae": table,
    }


def clean_history(alarms, day, days=7):
    # Only days strictly before the decision. Today's label cannot determine inclusion.
    return all(d not in alarms for d in range(day - days, day))


def maintenance():
    """Next-window maintenance and recurrence diagnostics from all 20 training streams."""
    xs, ys, controls = phm.prepare()
    held = [r for batch in ys for r in batch]
    train_tools = {key for key in phm.read_rows() if int(key[:2]) <= 7}
    held_tools = {key for key, d, m in held}
    disjoint([x[:2] for x in train_tools], [x[:2] for x in held_tools])
    require(len(held_tools) == 6 and min(d for t, d, m in held) > phm.BOUND // phm.DAY)
    alarms = defaultdict(set)
    active = defaultdict(set)
    for key in sorted(held_tools):
        with (phm.DIR / (key + ".faults")).open() as f:
            alarms[key].update(int(r["time"]) // phm.DAY for r in csv.DictReader(f))
        with (phm.DIR / (key + ".csv")).open() as f:
            active[key].update(
                (int(r["cut"]) - 1) // phm.DAY for r in csv.DictReader(f)
            )
    require(len({(t, d) for t, d, m in held}) == len(held))
    require(all(bool(m) == (d in alarms[t]) for t, d, m in held))
    previous = read("results/v10/pilot.json")["providers"]["OpenAI"]["phm"]
    require(previous["status"] == "ok")
    # The additional activity score uses only prior-day telemetry counts.
    methods = {
        "submitted": previous["predictions"],
        **controls,
        "activity": [[1 - v[0] / 24 for v in batch["query"]] for batch in xs],
    }
    b = phm.score(ys, previous["predictions"])
    require(b == previous["metrics"])
    ranked = {}
    for k, preds in methods.items():
        rows = [
            (int(bool(m)), p, t)
            for batch, z in zip(ys, preds, strict=True)
            for (t, d, m), p in zip(batch, z, strict=True)
        ]
        clean = [
            r
            for r, (t, d, _) in zip(rows, held, strict=True)
            if clean_history(alarms[t], d)
        ]
        ranked[k] = {
            "all": queue(rows),
            "after_7d_without_recorded_alarm": queue(clean),
        }
    audit_replay(ranked["submitted"]["all"], b["all_modes"])
    audit_replay(
        ranked["centroid"]["all"],
        read("results/v10/phm.json")["controls"]["centroid"]["all_modes"],
    )
    return {
        "candidate_windows": 99 * len(held_tools),
        "sensor_rows": sum(x[0] for x in phm.read_rows().values()),
        "eligible": len(held),
        "alarm_days_outside_eligible": sum(
            351 <= day < 450 for t in held_tools for day in alarms[t]
        )
        - sum(bool(m) for t, d, m in held),
        "no_alarm_no_next_window_signal": sum(
            not m and day not in active[t] for t, day, m in held
        ),
        "ranking": ranked,
    }


def lot_pairs(frame):
    """Split within lot by wafer position, never claim this is actual event time."""

    def levels(z):
        return z.groupby("lot").agg(
            bad=("failed", "sum"), n=("valid", "sum"), count=("index", "size")
        )

    first = levels(frame[frame["index"] <= 5])
    rest = levels(frame[frame["index"] > 5])
    ids = first.index[first["count"] == 5].intersection(rest.index[rest["count"] >= 5])
    targets = (rest.bad / rest.n).loc[ids].tolist()
    scores = (first.bad / first.n).loc[ids].tolist()
    return list(zip(targets, scores, ids.tolist(), strict=True))


def wafer_panel():
    # Evaluate morphology separately; the frozen model did not predict process failure rate.
    _, labels, controls, audit = wafer.prepare()
    observations = read("results/v11/pilot.json")["providers"]["OpenAI"]["wafer"]
    require(observations["status"] == "ok")
    legacy = read("results/v11/wafer.json")
    require(audit == legacy["audit"])
    morphology = {}
    for k, v in {
        "submitted": observations["predictions"],
        "nearest": controls["nearest"],
    }.items():
        z = wafer.score(labels, v)
        require(
            z
            == (
                observations["metrics"]
                if k == "submitted"
                else legacy["controls"]["nearest"]
            )
        )
        morphology[k] = {t: z[t] for t in ("n", "balanced_accuracy", "macro_f1")}
        morphology[k]["near_full"] = z["per_class"]["Near-full"]
    a = wafer.dataset()
    dev = a[~a.test]
    test = a[a.test]
    disjoint(dev.lot.unique().tolist(), test.lot.unique().tolist())
    # Test lots remain unchanged. Remove development maps with test-side fingerprints.
    removed = dev.fingerprint.isin(test.fingerprint)
    clean = dev[~removed]
    disjoint(clean.fingerprint.unique().tolist(), test.fingerprint.unique().tolist())
    fit = lot_pairs(clean)
    # A fixed upper-tail task; never choose the cut based on held events.
    high = sorted(y for y, p, g in fit)[math.ceil(0.99 * len(fit)) - 1]
    require(0 < high < 1)
    strict = test[test.unique_map]
    variants = {}
    for k, f in (("whole_test", test), ("singletons", strict)):
        pairs = lot_pairs(f)
        old = audit[
            "position_holdout_raw" if k == "whole_test" else "position_holdout_unique"
        ]
        require(len(pairs) == old["lots"])
        err = mean(abs(y - p) for y, p, g in pairs)
        require(math.isclose(err, old["first_five"]["mae"], abs_tol=1e-12))
        screen = queue([(int(y > 0.1), p, g) for y, p, g in pairs], sensitivity=False)
        audit_replay(screen, old["first_five"]["high_fail"])
        rare = queue([(int(y > high), p, g) for y, p, g in pairs], sensitivity=False)
        variants[k] = {
            "lots": len(pairs),
            "mae": err,
            "mean_fail": mean(y for y, p, g in pairs),
            "over_ten_percent": screen,
            "over_development_q99": rare,
        }
    return {
        "maps": audit["maps"],
        "lots": audit["lots"],
        "shared_before": audit["shared_raw"],
        "shared_after": 0,
        "dropped_development": int(removed.sum()),
        "development_lots_for_tail": len(fit),
        "development_q99": high,
        "morphology": morphology,
        "first_five_only": variants,
    }


def replay():
    require(plant_source.inventory() == read(plant_source.PIN))
    return {
        "scope": LIMIT,
        "new_model_calls": 0,
        "eligible_for_ranking": False,
        "source": read(plant_source.PIN),
        "B118": cmu(),
        "B119": bosch(),
        "B121": maintenance(),
        "X29": wafer_panel(),
    }


def walk(value):
    if isinstance(value, dict):
        if "review" in value:
            audit_queue(value)
        for item in value.values():
            walk(item)
    elif isinstance(value, list):
        for item in value:
            walk(item)
    elif isinstance(value, float):
        require(math.isfinite(value))


def audit_summary(d):
    walk(d)
    require(
        d["scope"] == LIMIT
        and d["eligible_for_ranking"] is False
        and d["new_model_calls"] == 0
    )
    require(d["source"] == read(plant_source.PIN))
    require(
        d["source"]["source_sha256"]
        == {k: v[1] for k, v in plant_source.files().items()}
    )
    cm = d["B118"]
    require(
        cm["partition"]
        == {"runs": [70, 34], "wafers": [869, 325], "abnormal": [65, 62]}
    )
    require(
        cm["development_examples"] == 256
        and cm["original_status"] == "invalid_or_unstable"
    )
    require(set(cm["ranking"]) == {"prevalence", "knn5", "posthoc_250ms"})
    for v in cm["ranking"].values():
        require(
            (
                v["n"],
                v["groups"],
                v["positive"],
                v["mixed_groups"],
                v["groups_with_positive"],
            )
            == (325, 34, 62, 0, 10)
        )
    require(set(cm["per_run"]) == set(cm["ranking"]))
    for scope in ("ranking", "per_run"):
        prior = cm[scope]["prevalence"]
        require(math.isclose(prior["ap"], prior["positive"] / prior["n"]))
        for q in prior["review"].values():
            require(math.isclose(q["recall"], q["reviewed"] / prior["n"]))
    for v in cm["per_run"].values():
        require((v["n"], v["groups"], v["positive"]) == (34, 34, 10))
    audit_replay(
        cm["ranking"]["posthoc_250ms"],
        read("results/v9/diagnostic.json")["ms"]["250"]["metrics"],
    )
    bo = d["B119"]
    sizes = bo["held_sizes"]
    require(
        bo["development_lots"] == 7
        and bo["development_wafers"] == 65
        and sizes == [10, 9, 4]
    )
    require(
        set(bo["mae"]) == {"median", "inverse_distance_squared", "development_profile"}
    )
    for k, row in bo["mae"].items():
        vals = row["lot_mae"]
        require(len(vals) == 3 and min(vals) >= 0 and row["lot_macro"] == mean(vals))
        require(
            row["pooled"]
            == sum(a * b for a, b in zip(vals, sizes, strict=True)) / sum(sizes)
        )
        require(row["worst"] == max(vals))
        require(
            row["drop_one_lot"] == [mean(vals[:i] + vals[i + 1 :]) for i in range(3)]
        )
        if k != "development_profile":
            require(
                math.isclose(
                    row["pooled"], read("results/v7/etch.json")[k]["mae"], abs_tol=1e-9
                )
            )
    ph = d["B121"]
    require(ph["sensor_rows"] == 82189440 and ph["eligible"] == 495)
    require(
        (
            ph["candidate_windows"],
            ph["alarm_days_outside_eligible"],
            ph["no_alarm_no_next_window_signal"],
        )
        == (594, 24, 13)
    )
    require(set(ph["ranking"]) == {"centroid", "constant", "activity", "submitted"})
    for z in ph["ranking"].values():
        require(set(z) == {"all", "after_7d_without_recorded_alarm"})
        m = z["all"]
        require(
            (m["n"], m["groups"], m["positive"], m["max_positive_in_group"])
            == (495, 6, 44, 31)
        )
        c = z["after_7d_without_recorded_alarm"]
        require((c["n"], c["positive"], c["groups"]) == (337, 7, 6))
    audit_replay(
        ph["ranking"]["submitted"]["all"],
        read("results/v10/pilot.json")["providers"]["OpenAI"]["phm"]["metrics"][
            "all_modes"
        ],
    )
    audit_replay(
        ph["ranking"]["centroid"]["all"],
        read("results/v10/phm.json")["controls"]["centroid"]["all_modes"],
    )
    wm = d["X29"]
    require(
        (wm["maps"], wm["lots"], wm["shared_before"], wm["shared_after"])
        == (811457, 46293, 12502, 0)
    )
    require(
        0 < wm["development_q99"] < 1
        and wm["dropped_development"] == 74590
        and wm["development_lots_for_tail"] == 18384
    )
    for k, f in (
        ("whole_test", "position_holdout_raw"),
        ("singletons", "position_holdout_unique"),
    ):
        sample = wm["first_five_only"][k]
        orig = read("results/v11/wafer.json")["audit"][f]
        require(
            sample["lots"] == orig["lots"] and sample["mean_fail"] == orig["mean_fail"]
        )
        require(abs(sample["mae"] - orig["first_five"]["mae"]) < 1e-12)
        audit_replay(sample["over_ten_percent"], orig["first_five"]["high_fail"])
        require(
            sample["over_development_q99"]["positive"]
            == (59 if k == "whole_test" else 55)
        )
        for name in ("over_ten_percent", "over_development_q99"):
            evidence = sample[name]
            require(evidence["groups"] == evidence["n"] == sample["lots"])
    for name, orig in (
        (
            "submitted",
            read("results/v11/pilot.json")["providers"]["OpenAI"]["wafer"]["metrics"],
        ),
        ("nearest", read("results/v11/wafer.json")["controls"]["nearest"]),
    ):
        z = wm["morphology"][name]
        require(z["near_full"] == orig["per_class"]["Near-full"])
        require(all(z[k] == orig[k] for k in ("n", "balanced_accuracy", "macro_f1")))

    return {
        "B118_mixed_test_runs": cm["ranking"]["knn5"]["mixed_groups"],
        "B119_profile_lot_macro": bo["mae"]["development_profile"]["lot_macro"],
        "B121_no_recent_alarm_positives": ph["ranking"]["submitted"][
            "after_7d_without_recorded_alarm"
        ]["positive"],
        "X29_cross_split_fingerprints": wm["shared_after"],
        "rankable": False,
        "enterprise": "pending",
    }


def verify():
    return audit_summary(read(RESULT))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument(
        "--native",
        action="store_true",
        help="Reconstruct and compare from verified public source caches",
    )
    group.add_argument(
        "--emit", action="store_true", help="Reconstruct and print full aggregate JSON"
    )
    args = cli.parse_args()
    if args.emit:
        d = replay()
        audit_summary(d)
        output(d)
        return
    if args.native:
        require(encode(replay()) == encode(read(RESULT)))
    output(verify())


if __name__ == "__main__":
    main()

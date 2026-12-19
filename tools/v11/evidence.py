"""Network-free and model-free verification of v0.11.0 public artifacts."""

import argparse, csv
from pathlib import Path
from statistics import mean
from v6.seal import valid
from v10.evidence import inventory as baseline
from v11 import refresh, rca, curves, wafer, pilot, diagnostics
from v11.core import D, R, digest, require, read, output, bounded

LOCK = R / "manifest.json"


def integrity():
    paths = [
        p
        for root in [D, R, Path("tools/v11")]
        for p in root.iterdir()
        if p.is_file() and p != LOCK
    ]
    paths += list(
        map(
            Path,
            [
                "requirements-v11.txt",
                "tools/v8/worker.py",
                "tools/v8/blind.py",
                "tools/v8/trial.py",
                "tools/v10/core.py",
                "tools/v10/pilot.py",
                "tools/v9/fab.py",
                "tools/v9/assets.py",
                "tools/v6/seal.py",
                "data/v9/review.csv",
                "data/v10/upgrade.json",
                "vendor/ramulator2.tar.gz",
                "tests/test_bench_v11.py",
            ],
        )
    )
    return {str(p): digest(p) for p in sorted(paths)}


def inventory():
    old = baseline()
    with (D / "review.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    require([r["id"] for r in rows] == old["remaining_p1"] and len(rows) == 18)
    require(
        all(
            valid(r["sha256"])
            and Path(r["evidence11"]).is_file()
            and r["limit11"]
            and r["value11"]
            for r in rows
        )
    )
    used = [r["id"] for r in rows if r["mode11"] != "待接入"]
    require(
        set(used)
        == {q["id"] for q in read(D / "assets.json") if q["id"].startswith("B")}
    )
    require(len(used) == 7 and len({r["sha256"] for r in rows}) == 17)
    return dict(
        reviewed=len(rows),
        integrated=used,
        pending_p1=[r["id"] for r in rows if r["id"] not in used],
        pending_all=old["remaining"] - len(used),
    )


def audit_pilot(plan, trial):
    require(
        plan["rankable"] is False
        and plan["enterprise"] == "pending"
        and plan["budget"] == pilot.trial.BUDGET
    )
    require(
        trial["plan"] == digest(pilot.PLAN)
        and plan["runner"] == digest(Path(pilot.__file__))
    )
    providers = trial["providers"]
    require(
        providers.keys() == set(pilot.trial.WIRES)
        and {k for k, v in providers.items() if v is not None} == {"OpenAI"}
    )
    hits = providers["OpenAI"]
    require(hits.keys() == pilot.TASKS.keys())
    for k, t in hits.items():
        spec = plan["tasks"][k]
        require(
            t["status"] == "ok"
            and valid(t["response_sha256"])
            and valid(t["source_hash"])
        )
        require(
            bounded(t["tokens"], 1, plan["budget"]["tokens"])
            and bounded(t["seconds"], 0, plan["budget"]["seconds"])
        )
        require(len(t["predictions"]) == spec["batches"])
        require(read(R / (k + ".json"))["controls"] == spec["controls"])
        require(digest(Path(pilot.TASKS[k].__file__)) == spec["module_hash"])
    w = hits["wafer"]["metrics"]
    y = []
    p = []
    for i, row in enumerate(w["confusion_true_rows"]):
        for j, n in enumerate(row):
            require(type(n) == int and 0 <= n <= 2174)
            y.extend([i] * n)
            p.extend([j] * n)
    require(
        w == wafer.score([y], [p])
        and w["n"] == 2174 == sum(map(len, hits["wafer"]["predictions"]))
    )
    c = hits["curves"]["metrics"]
    source = read(R / "curves.json")
    require(
        sum(map(len, hits["curves"]["predictions"]))
        == 12580
        == source["processed_measurements"]
    )
    require(c["by_platform"].keys() == source["folds"].keys())
    for name, fold in source["folds"].items():
        require(
            name.split("-")[1] not in fold["source_platforms"]
            and fold["n"] == c["by_platform"][name]["all"]["n"]
        )
    for family in curves.GROUPS:
        for part in ("all", "high"):
            require(
                c["macro_mae_ns"][family][part]
                == mean(
                    t[part]["mae_ns"]
                    for k, t in c["by_platform"].items()
                    if k.startswith(family + "-")
                )
            )
    require(
        read(R / "diagnostics.json")["platforms"]
        == diagnostics.jackknife(c, source["controls"]["platform_knn"])
    )
    return dict(
        wafer_macro_recall=w["balanced_accuracy"], platform_mae_ns=c["macro_mae_ns"]
    )


def audit_engineering():
    clocks = read(R / "refresh.json")
    s = clocks["summary"]
    require(
        s == refresh.summarize(clocks["rows"])
        and s["probes"] == 477
        and s["mismatches"] == 0
        and s["distinct_detected"] == s["unique_faults"] == 162
    )
    require(read(R / "rca.json") == rca.replay())
    v = read(R / "vendor.json")
    require(len(v["rows"]) == 72 and v["naive_false_reject"] == v["accepted"] == 48)
    a = read(R / "archive.json")
    require(
        a["B082"]["metrics"] == 450
        and sum(r["all_pass"] for r in a["B086"]["by_mode"].values()) == 180
        and len(a["B114"]["disagree"]) == 9
    )
    t = read(R / "timing.json")
    require(
        t["bounded"] == 7
        and len(t["rows"]) == 8
        and all(
            z["extended_control"] == "counterexample" and z["extended"] == "pass"
            for z in t["rows"].values()
        )
    )
    require(len(read(R / "rtl.json")["B029"]["mutants"]) == 17)
    geom = read(R / "placement.json")
    require(
        len(geom) == 4
        and all(
            t["collapsed"]["overlap_pairs"] > 0 and t["x"]["macro_center_hpwl_um"] > 0
            for t in geom.values()
        )
    )
    return s


def verify():
    require(read(LOCK) == integrity())
    return dict(
        **inventory(),
        refresh=audit_engineering(),
        pilot=audit_pilot(read(pilot.PLAN), read(R / "pilot.json")),
        rankable=False,
        enterprise="pending",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hashes", action="store_true")
    output(integrity() if parser.parse_args().hashes else verify())

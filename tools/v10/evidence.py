"""Public aggregate verification, independent of optional upstream tools and sealed assets."""

import argparse
import csv
from collections import Counter
from pathlib import Path

from v6.seal import valid

from v10 import cases, pilot
from v10.core import D, R, digest, output, read, require, sha

LOCK = R / "manifest.json"


def integrity():
    files = [
        p
        for root in (D, R, Path("tools/v10"))
        for p in root.iterdir()
        if p.is_file() and p != LOCK
    ]
    files.extend(
        map(
            Path,
            [
                "requirements-v10.txt",
                "data/v9/review.csv",
                "tools/v9/fab.py",
                "tools/v8/blind.py",
                "tools/v8/worker.py",
                "tools/v8/trial.py",
                "tools/v8/evidence.py",
            ],
        )
    )
    return {str(p): digest(p) for p in sorted(files)}


def inventory():
    with open("data/v9/review.csv", encoding="utf-8-sig") as f:
        original = list(csv.DictReader(f))
    flags = read(D / "upgrade.json")
    old = {
        o["id"] for o in original if o["priority"] == "P1" and o["mode09"] == "待接入"
    }
    require(len(old) == 25 and len(flags) == 7 and flags.keys() <= old)
    require(
        {s["id"] for s in read(D / "assets.json") if s["id"].startswith("B")}
        == flags.keys()
    )
    require(all((R / (k[3] + ".json")).is_file() for k in flags.values()))
    return dict(
        added=sorted(flags),
        remaining_p1=sorted(old - flags.keys()),
        remaining=sum(o["mode09"] == "待接入" for o in original) - len(flags),
    )


def control_totals():
    net = read(R / "netlist.json")
    ok = net["families"]
    require(
        len(ok) == 24
        and all(
            v["total"] == v["accepted"] and v["negative_accepted"] == 0
            for v in ok.values()
        )
    )
    require(all(r["ok"] == r["upstream"] for r in net["examples"]))
    drc = read(R / "drc.json")
    clean = [e for e in drc["details"].values() if e["eligible"]]
    require(
        len(clean) == drc["clean_rules"]
        and sum(int(t["minus"]) + int(t["plus"]) for t in clean)
        == drc["original_kills"]
    )
    require(drc["mutants"] == drc["augmented_kills"] == len(clean) * 2)
    dft = read(R / "dft.json")
    require(dft["status"] == Counter(e["status"] for e in dft["detail"].values()))
    require(
        sum(e.get("muxes", 0) for e in dft["detail"].values())
        == dft["verified_muxes"]
        == dft["rejected_swaps"]
    )
    rtl = read(R / "rtl.json")
    a, b = (rtl[i]["by_case"] for i in ("original", "enhanced"))
    require(
        a.keys() == b.keys()
        and Counter(a[k] + "->" + b[k] for k in a) == rtl["matched"]
    )
    fab = read(R / "fab.json")
    require(fab["oracle"]["complete"] == 200 and fab["negative"]["complete"] == 0)
    require(
        sum(fab["bm25"][k]["complete"] for k in ("single", "multiple"))
        == fab["bm25"]["overall"]["complete"]
    )
    wafer = read(R / "wafer.json")
    require(
        wafer["symmetry_groups"]
        == wafer["held"] + wafer["training"] + wafer["quarantined"]
    )
    for grade in wafer["controls"].values():
        require(
            sum(g["n"] for g in grade["groups"].values()) == grade["n"] == wafer["held"]
        )
        require(
            sum(g["hits"] for g in grade["groups"].values()) / grade["n"]
            == grade["exact"]
        )
    require(cases.replay() == read(R / "cases.json"))
    return dict(
        netlist=sum(v["total"] for v in ok.values()),
        upstream_demo=len(net["examples"]),
        demo_pass=sum(r["ok"] for r in net["examples"]),
        internal_tickets=0,
    )


def inspect_trial(plan, r):
    require(
        r["plan"] == digest(pilot.PLAN)
        and plan["packet_manifest"] == digest(D / "packets.json")
    )
    require(
        plan["rankable"] is False
        and plan["enterprise"] == "pending"
        and plan["budget"] == pilot.trial.BUDGET
    )
    require(plan["model"] == pilot.trial.MODEL and list(pilot.TASKS) == plan["order"])
    require(
        r["providers"].keys() == pilot.trial.WIRES.keys()
        and all(v is None for k, v in r["providers"].items() if k != "OpenAI")
    )
    actual = r["providers"]["OpenAI"]
    require(actual.keys() == plan["tasks"].keys() == pilot.TASKS.keys())
    for k, row in actual.items():
        lock = plan["tasks"][k]
        require(lock["module_hash"] == digest(Path(pilot.TASKS[k].__file__)))
        require(lock["schema_hash"] == sha((pilot.HEADER + pilot.PROMPT[k]).encode()))
        require(
            valid(row["source_hash"])
            and valid(row["response_sha256"])
            and 0 < row["seconds"] <= 240
            and 0 < row["tokens"] <= 64000
        )
        if k == "isolate":
            require(
                row["status"] == "invalid_or_unstable"
                and not {"predictions", "metrics"} & row.keys()
            )
        else:
            require(
                row["status"] == "ok" and len(row["predictions"]) == lock["batches"]
            )
            require(
                all(
                    type(q) in (int, float) and 0 <= q <= 1
                    for v in row["predictions"]
                    for q in v
                )
            )
    extra = read(R / "sensitivity.json")
    require(
        extra["posthoc"] and extra["source_hash"] == actual["isolate"]["source_hash"]
    )
    m = extra["500"]["metrics"]
    require(m["full"]["hits"] - m["partial"]["hits"] == m["lost"] - m["gained"])
    for k in ("full", "partial"):
        a = m[k]
        require(
            a["n"] == 132
            and sum(t["hits"] for t in a["products"])
            == sum(t["hits"] for t in a["by_cardinality"])
            == a["hits"]
        )
        require(a["exact"] == a["hits"] / a["n"])
    require(
        actual["phm"]["metrics"]["all_modes"]["n"]
        == sum(map(len, actual["phm"]["predictions"]))
    )
    require(
        actual["transfer"]["metrics"]["cells"]
        == sum(map(len, actual["transfer"]["predictions"]))
    )
    return {k: r["status"] for k, r in actual.items()}


def verify():
    require(read(LOCK) == integrity())
    return dict(
        **inventory(),
        **control_totals(),
        results=inspect_trial(read(pilot.PLAN), read(R / "pilot.json")),
        enterprise="pending",
        rankable=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hashes", action="store_true")
    output(integrity() if parser.parse_args().hashes else verify())

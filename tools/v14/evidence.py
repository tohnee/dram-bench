"""Offline and standard library only. No hidden data, cloud client or upstream RTL needed."""

import argparse
import csv
from pathlib import Path

from v6.seal import valid
from v11.core import bounded, digest, output, read, require
from v13.evidence import index as previous

from v14 import audit, panel, prospective, traced, transfer
from v14.inputs import D, R

MANIFEST = R / "manifest.json"


def index():
    history = previous()
    with (D / "review.csv").open() as f:
        rows = list(csv.DictReader(f))
    require([a["id"] for a in rows] == history["pending_p1"] and len(rows) == 6)
    require(
        all(
            all(a.values())
            and Path(a["evidence14"]).is_file()
            and a["source"].startswith("https://")
            for a in rows
        )
    )
    partial = [a["id"] for a in rows if a["mode14"] != "待接入"]
    require(partial == ["B049", "B109"])
    return {
        "reviewed": 6,
        "partial": partial,
        "full_original": 0,
        "pending_p1": [a["id"] for a in rows if a["id"] not in partial],
        "pending_all": history["pending_all"] - len(partial),
    }


def hashes():
    paths = {
        p
        for base in [D, R, Path("tools/v14")]
        for p in base.iterdir()
        if p.is_file() and p != MANIFEST
    }
    paths.update(Path("tests").glob("test_*v14.py"))
    paths.update(map(Path, read(panel.LOCK)["files"]))
    paths.update(
        map(
            Path,
            [
                "data/v13/review.csv",
                "data/v13/assets.json",
                "data/v12/timing-openhbm.json",
                "results/v13/manifest.json",
                "results/v13/gates.json",
                "results/v13/field-votes.json",
                "tools/v13/field_trial.py",
                "tools/v13/lineage.py",
                "tools/v13/assets.py",
                "tools/v13/mixed.py",
                "tools/v13/papers.py",
                "tools/v13/evidence.py",
                "tools/v13/timing.py",
                "tools/v12/timing_rtl.py",
                "tools/v12/timing.py",
                "tools/v12/field.py",
                "tools/v7/custody.py",
                "tools/v9/assets.py",
                "tools/v10/custody.py",
                "vendor/ramulator2.tar.gz",
                "requirements-v14.txt",
            ],
        )
    )
    return {str(p): digest(p) for p in sorted(paths)}


def verify():
    require(read(MANIFEST) == hashes())
    plan = panel.check()
    require(traced.grade(read(traced.OBS)) == read(R / "traced.json"))
    s = read(R / "scores.json")
    require(
        audit.replay() == read(R / "summary.json")
        and prospective.replay() == read(R / "windows.json")
    )
    receipts = set()
    valid_calls = 0
    for k, m in plan["order"]:
        rec = s["models"][m][k]
        q = rec["request"]
        require(
            q["ordinary"] is True
            and q["has_credits"] is False
            and q["below_80"] is True
        )
        require(
            q["task"] == k
            and q["model"] == m
            and q["plan"] == s["plan"]
            and q["start"] > plan["traffic"]["end"]
        )
        require(bounded(rec["tokens"], 1, 64000) and bounded(rec["seconds"], 0, 240))
        require(
            valid(rec["receipt"])
            and valid(rec["source"])
            and rec["receipt"] not in receipts
        )
        receipts.add(rec["receipt"])
        valid_calls += int(rec["status"] == "ok")
    require(
        len(receipts) == 9
        and valid_calls == 8
        and s["models"]["gpt-6.2-astra"]["row"]["status"] == "invalid_prediction"
    )
    agg = s["private_aggregates"]
    require(
        sum(agg["late_histogram"]) == 48
        and agg["failed_integrity"] == 0
        and sum(agg["late_histogram"][2:])
        == s["controls"]["traffic"]["hold"]["counts"]["bad"]
    )
    require(transfer.plan() == read(transfer.LOCK))
    r = read(R / "transfer.json")
    v = read(transfer.VOTES)
    require(v["spec"] == digest(transfer.LOCK) and set(v["votes"]) == set(panel.MODELS))
    for m, p in v["votes"].items():
        require(len(p) == 151 and all(panel.risk.valid(q, 1) for q in p))
        require(sum(q[0] <= 1 / 9 for q in p) == r["models"][m]["counts"]["release"])
        audit.validate(r["models"][m], r["models"]["rule"]["by_group"])
    t = read(R / "timing.json")
    require(len(t["ddr"]) == 96 and all(a["rtl"] == "011" for a in t["ddr"]))
    require(
        len(t["hbm"]) == 25 and all(a["pre"] == a["reopen"] == "011" for a in t["hbm"])
    )
    require(
        t["detected"]
        == sum(v != a["pre"] for a in t["hbm"] for v in a["minus_one_ck"].values())
    )
    require(
        read(R / "maps.json")["official_vqa_questions"] == 0
        and read(R / "dfi.json")["die_events"] == 0
    )
    require(
        read(R / "constraints.json")["checked_paths"] == 40
        and read(R / "dwc.json")["detected"] == 17
    )
    a = read(R / "appendix.json")
    require(
        all(a["B049"]["fig7"].values())
        and all(a["B109"]["appendix"].values())
        and a["official"] is False
    )
    return {
        "verified_files": len(hashes()),
        "inventory": index(),
        "requests": len(receipts),
        "valid": valid_calls,
        "vendors": 1,
        "hidden_verified": False,
        "enterprise": "pending",
        "natural_die_failures": dict.fromkeys(["DDR5", "HBM3", "HBM4"]),
        "jedec_coverage": None,
        "rankable": False,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--hashes", action="store_true")
    output(hashes() if cli.parse_args().hashes else verify())

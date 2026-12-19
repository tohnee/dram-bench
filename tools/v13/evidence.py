"""Public verification of frozen tests and observations without network, VM or private data."""

import argparse
import csv
from pathlib import Path

from v6.seal import valid
from v11.core import bounded, digest, output, read, require
from v12.events import MODELS
from v12.evidence import inventory as previous

from v13 import analysis, followup, gate, timing, witness
from v13 import field_trial as field
from v13.field_lock import ORIGINAL, receipt_plan
from v13.panel import D, R

MANIFEST = R / "manifest.json"


def index():
    old = previous()
    with (D / "review.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    require([a["id"] for a in rows] == old["pending_p1"] and len(rows) == 8)
    require(
        all(
            all(a.values())
            and Path(a["evidence13"]).is_file()
            and a["source"].startswith("https://")
            for a in rows
        )
    )
    partial = [a["id"] for a in rows if a["mode13"] != "待接入"]
    require(partial == ["B115", "B116"])
    return {
        "reviewed": len(rows),
        "partial": partial,
        "full_original": 0,
        "pending_p1": [a["id"] for a in rows if a["id"] not in partial],
        "pending_all": old["pending_all"] - len(partial),
    }


def hashes():
    paths = {
        p
        for root in (D, R, Path("tools/v13"))
        for p in root.iterdir()
        if p.is_file() and p != MANIFEST
    }
    paths.update(Path("tests").glob("test_*v13.py"))
    paths.update(
        map(
            Path,
            [
                "requirements-v13.txt",
                "data/v12/upstream.csv",
                "results/v12/manifest.json",
                "tools/v12/field.py",
                "tools/v12/statistics12.py",
                "tools/v12/evidence.py",
                "tools/v7/custody.py",
                "tools/v7/panel.py",
                "tools/v6/seal.py",
                "tools/v10/custody.py",
                "tools/v11/core.py",
                "tools/v10/core.py",
                "tools/v9/assets.py",
                "vendor/ramulator2.tar.gz",
            ],
        )
    )
    paths.update(map(Path, read(D / "protocol.json")["files"]))
    return {str(p): digest(p) for p in sorted(paths)}


def verify_field():
    require(field.plan() == read(field.LOCK) and receipt_plan(field.LOCK) == ORIGINAL)
    data = read(R / "field.json")
    votes = read(field.RAW)
    require(
        data["plan"] == ORIGINAL
        and data["rankable"] is False
        and data["post_hoc"] is True
    )
    require(
        data["audit"]["physical_dies"] is None and data["audit"]["version"] == "HBM2"
    )
    require(
        data["positive"] + data["negative"] + data["censored"] == data["total"] == 360
    )
    require(set(votes) == set(data["models"]) == set(MODELS))
    receipts = set()
    for name, a in votes.items():
        if a["status"] != "missing":
            require(valid(a["receipt"]) and a["receipt"] not in receipts)
            receipts.add(a["receipt"])
            q = a["request"]
            require(
                q["plan"] == ORIGINAL
                and q["model"] == name
                and all(q[k] is True for k in ("ordinary", "under_limit", "no_credits"))
            )
        if a["status"] == "ok":
            require(
                valid(a["source"])
                and bounded(a["tokens"], 1, 64000)
                and bounded(a["seconds"], 0, 240)
            )
        else:
            require(
                a["status"] in ("missing", "timeout", "over_budget", "invalid_session")
                and "votes" not in a
            )
        z = data["models"][name]
        if a.get("votes") is None:
            require(z is None)
            continue
        require(len(a["votes"]) == 360 and all(bounded(v, 0, 1) for v in a["votes"]))
        require(bounded(z["brier"], 0, 1) and z["sites"] == 6 and z["groups"] == 44)
    require(
        data["controls"]["constant"]["brier"] == 0.25
        and read(R / "strata.json")["eligible_sites"] == 6
    )
    return len(receipts)


def verify():
    require(read(MANIFEST) == hashes())
    main = analysis.report(read(R / "panel.json"), read(R / "controls.json"))
    require(main == read(R / "summary.json") and main["requests"] == 9)
    require(gate.replay() == read(R / "gates.json"))
    require(followup.plan() == read(followup.LOCK))
    require(
        witness.audit() == read(R / "witness.json")
        and followup.report() == read(R / "followup.json")
    )
    t = read(R / "timing.json")
    require(timing.summary(t["rows"]) == t["summary"] and t["jedec_coverage"] is None)
    d = read(R / "device.json")
    require(all(x is None for x in d["natural_failure_counts"].values()))
    mixed = read(R / "mixed.json")
    a = mixed["audit"]
    require(
        a["train"]
        + a["test"]
        + a["conflicting_maps"]
        + a["duplicate_or_dihedral_extras"]
        + a["bad_maps"]
        == a["n"]
        == 38015
    )
    require(
        a["test"] == mixed["baseline"]["n"] == 29000
        and mixed["vqa_original_tasks"] == 0
    )
    require(
        read(R / "shift.json")["all"]["readable"] == 207
        and read(R / "fin.json")["iterations"] == 50
    )
    require(len(read(R / "constraint.json")["probes"]) == 13)
    return {
        "inventory": index(),
        "verified": len(hashes()),
        "requests": main["requests"],
        "additional_hbm2_requests": verify_field(),
        "model_hosts": 1,
        "public_action_sequences": 180,
        "hidden_inputs_verified": False,
        "rankable": False,
        "enterprise": "pending",
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--hashes", action="store_true")
    opt = cli.parse_args()
    output(hashes() if opt.hashes else verify())

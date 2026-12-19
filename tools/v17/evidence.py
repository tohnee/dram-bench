"""Public v0.17 release verification. No provider or guest-code execution."""

import sys
from pathlib import Path

from v11.core import digest, output, read, require

from v17 import audit, device, eda, field, position, replica, source, trial, wafer
from v17.trial import R

MANIFEST = R / "manifest.json"
SUMMARY = R / "summary.json"


def summarize():
    audit.snapshots()
    primary = read(R / "field.json")
    secondary = read(R / "secondary.json")
    first = read(field.PRED)
    second = read(replica.STAMP)
    audit.receipts(first, source.ASSETS)
    audit.receipts(second, source.SECOND, first)
    require(
        primary["predictions"] == digest(field.PRED)
        and secondary["vote_pin"] == digest(replica.STAMP)
    )
    require(secondary["serial_overlap"] == 0 and first["cache"] != second["cache"])
    status = {}
    rolling = read(R / "rolling.json")
    require(rolling["posthoc"] is True and rolling["new_calls"] == 0)
    for label, report, meta in [
        ("primary", primary, first),
        ("replica", secondary, second),
    ]:
        require(report["enterprise"] == "pending" and report["rankable"] is False)
        c = report.get("cohort", report)
        n, b = c["n"], c["positives"]
        excluded = sum(c["excluded"].values()) if label == "primary" else c["no_window"]
        require(c["members"] - excluded == meta["n_before_join"] == n + c["prior"])
        require(0 < b <= n and 0 <= c["without_tail_negative"] <= n - b)
        methods = report["methods"]
        queues = secondary["queue_" + label]
        audit.validate(methods, queues, n, b, label == "replica")
        require(set(rolling[label]) == set(methods))
        for q in rolling[label].values():
            require(q["n"] == n and q["positive"] == b)
            require(q["release"] == n - q["review"] and q["review"] <= n // 20)
            require(
                0 <= q["hits"] <= min(q["review"], b)
                and q["miss"] == b - q["hits"]
                and q["risk"] == q["miss"] / q["release"]
            )
        status[label] = {
            "n": n,
            "positive": b,
            "review": n // 20,
            "nominal_rate": b / n,
            "by_method": {
                k: {
                    "AP": m["all"]["AP"],
                    "caught": m["all"]["queues"]["5"]["hits"],
                    "arrival_hits": queues[k]["hits"],
                    "arrival_reviews": queues[k]["review"],
                    "rolling_hits_posthoc": rolling[label][k]["hits"],
                }
                for k, m in methods.items()
            },
        }
    return {
        "version": "0.17.0",
        "panel": status,
        "sessions": len(audit.KEYS),
        "repeats": 3,
        "new_paid_calls": 0,
        "providers": ["OpenAI"],
        "absent": trial.plan()["vendors"][1:],
        "low_rate_diagnostics": read(R / "diagnostics.json"),
        "position": position.verify(),
        "device": device.verify(),
        "eda": eda.verify(),
        "wafer": wafer.verify(),
        "p1_original_complete": [],
        "p1_partial": ["B006", "B060", "B061", "B111"],
        "controlled_evidence": {
            p: {track: None for track in ("same-site", "new-site", "held-product")}
            for p in ("DDR5", "HBM3", "HBM4")
        },
        "enterprise": "pending",
        "jedec_fraction": None,
        "rankable": False,
    }


def hashes():
    files = {
        p
        for folder in [Path("tools/v17"), Path("data/v17"), R]
        for p in folder.iterdir()
        if p.is_file() and p != MANIFEST
    }
    for mask in ("tests/test_v17*.py", "docs/*-v17.zh.md"):
        files.update(Path(".").glob(mask))
    files.update(Path(p) for p in trial.plan()["files"])
    files.update(Path(p) for p in read(audit.CUSTODY)["supplement_files"])
    files.update(
        Path(p)
        for p in [
            "tools/v16/field_control.py",
            "tools/v4/decision.py",
            "tools/v16/plant_source.py",
            "requirements-v17.txt",
            "results/v16/manifest.json",
        ]
    )
    return {str(p): digest(p) for p in sorted(files)}


def verify():
    require(read(MANIFEST) == hashes() and read(SUMMARY) == summarize())
    return {
        "verified_files": len(hashes()),
        "version": "0.17.0",
        "enterprise": "pending",
        "rankable": False,
    }


if __name__ == "__main__":
    output(
        {"summary": summarize, "hashes": hashes, "verify": verify}[
            sys.argv[1] if sys.argv[1:] else "verify"
        ]()
    )

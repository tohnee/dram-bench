"""Revalidate the public v0.18 evidence with the Python standard library only."""

import sys
from pathlib import Path

from v11.core import digest, encode, output, read, require

from v18 import arms, audit, device, eda, trial, view, wafer
from v18.source import D, R

SUMMARY = R / "summary.json"
MANIFEST = R / "manifest.json"


def summary():
    intake = arms.status()
    require(
        intake["enterprise"] == "pending"
        and intake["scores"] is None
        and not intake["rankable"]
    )
    require(all(x is None for x in intake["arms"].values()))
    require(
        sum(v is None for row in intake["matrix"].values() for v in row.values()) == 9
    )
    return {
        "version": "0.18.0",
        "enterprise": "pending",
        "rankable": False,
        "four_arms": intake,
        "public_DDR4": audit.verify(),
        "device": device.verify(),
        "engineering": eda.verify(),
        "wafer": wafer.verify(),
        "p1_original_complete": [],
        "p1_partial": ["B006", "B060", "B061", "B111"],
        "paid_fallback": False,
        "jedec_coverage": None,
    }


def hashes():
    paths = {
        p
        for d in [D, R, Path("tools/v18")]
        for p in d.iterdir()
        if p.is_file() and p != MANIFEST
    }
    paths.update(Path(p) for p in trial.plan()["files"])
    for mask in ("tests/test_v18*.py", "docs/*-v18.zh.md", "tools/v17/eda*.py"):
        paths.update(Path(".").glob(mask))
    for dep in [
        "tools/v17/cohort.py",
        "tools/v17/wafer_review.py",
        "tools/v16/field_control.py",
        "tools/v13/mixed.py",
        "tools/v14/maps.py",
        "tools/v15/vqa.py",
        "requirements-v18.txt",
        "results/v17/manifest.json",
        "web/review-v18.html",
    ]:
        paths.add(Path(dep))
    return {str(p): digest(p) for p in sorted(paths)}


def verify():
    require(hashes() == read(MANIFEST))
    require(encode(summary()) == encode(read(SUMMARY)))
    require(view.PAGE.read_text(encoding="utf-8") == view.render())
    return {
        "version": "0.18.0",
        "verified_files": len(hashes()),
        "rankable": False,
        "enterprise": "pending",
    }


if __name__ == "__main__":
    output(
        {"summary": summary, "hashes": hashes, "verify": verify}[
            sys.argv[1] if sys.argv[1:] else "verify"
        ]()
    )

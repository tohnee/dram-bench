"""Standard-library offline verification. No access to candidate code or private items."""

import csv
import sys
from pathlib import Path

from v11.core import digest, output, read, require
from v14.evidence import index as previous

from v15 import audit, lab, pack, panel, rig
from v15.pack import D, R

MANIFEST = R / "manifest.json"


def index():
    prior = previous()
    with (D / "review.csv").open() as f:
        rec = list(csv.DictReader(f))
    require(
        [r["id"] for r in rec]
        == prior["pending_p1"]
        == ["B006", "B060", "B061", "B111"]
    )
    require(
        all(
            all(r.values())
            and Path(r["evidence15"]).is_file()
            and r["mode15"] == "待接入"
            and r["source"].startswith("https://")
            for r in rec
        )
    )
    return {
        "reviewed": len(rec),
        "pending_p1": prior["pending_p1"],
        "full_original": 0,
        "pending_all": prior["pending_all"],
    }


def hashes():
    paths = {
        f
        for folder in (D, R, Path("tools/v15"))
        for f in folder.iterdir()
        if f.is_file() and f != MANIFEST
    }
    paths.update(Path("tests").glob("test_*v15.py"))
    paths.update(map(Path, read(panel.LOCK)["files"]))
    paths.update(
        map(
            Path,
            [
                "requirements-v15.txt",
                "vendor/ramulator2.tar.gz",
                "data/v14/review.csv",
                "data/v14/primary-assets.json",
                "results/v14/manifest.json",
                "tools/v14/audit.py",
                "tools/v14/evidence.py",
                "tools/v14/cohort.py",
                "tools/v14/inputs.py",
                "tools/v14/maps.py",
                "tools/v14/constraints.py",
                "tools/v13/assets.py",
                "tools/v13/lineage.py",
                "tools/v13/papers.py",
                "tools/v13/timing.py",
                "tools/v13/constraint.py",
                "tools/v12/timing.py",
                "tools/v12/field.py",
                "tools/v12/timing_rtl.py",
                "tools/v10/custody.py",
                "tools/v9/assets.py",
                "tools/v7/custody.py",
            ],
        )
    )
    return {str(f): digest(f) for f in sorted(paths)}


def verify():
    require(hashes() == read(MANIFEST))
    summary = audit.summarize()
    require(summary == read(R / "summary.json"))
    require(
        summary["valid_primary"] == 6
        and summary["calls"] == 9
        and not summary["rankable"]
    )
    require(
        summary["reserve"] == 72
        and summary["pair_policy_next_round"]
        == {"bank": "diagnostic", "fifo": "admission", "window": "admission"}
    )
    require(
        all(not v for v in summary["per_die_lots"].values())
        and summary["jedec_fraction"] is None
    )
    hardware = read(R / "rig.json")
    require(rig.public() == [r["pins"] for r in hardware["records"]])
    for row in hardware["records"]:
        require(
            rig.verdict(row["pins"], row["observed"]) == row["fail"]
            and not rig.verdict(row["pins"], row["counterfactual"])
        )
    require(
        sum(v["failed"] for v in hardware["families"].values())
        == sum(r["fail"] for r in hardware["records"])
        == 44
    )
    require(lab.replay() == read(R / "lab.json"))
    b = read(R / "burst.json")
    require(
        len(b["kill"]) == 17
        and b["total_simulations"] == 1920
        and b["transfer_detected"] == 16
        and b["short_plus_partial_transfer"] == 17
    )
    timing = read(R / "timing.json")
    require(
        len(timing["rows"]) == 81
        and timing["coverage_jedec"] is None
        and timing["checks"] == 1458
    )
    require(
        all(
            len(v["checks"]) == 6 and all(b == "011" for a, b in v["checks"].values())
            for v in timing["rows"]
        )
    )
    require(
        timing["counts"] == {"masked": 18, "only_intermediate": 18, "changed_last": 36}
    )
    require(
        read(R / "state.json")["stable"] == 60
        and read(R / "vqa.json")["official_questions_run"] == 0
    )
    require(read(R / "plic.json")["exception_authorized"] is False)
    require(pack.D == D)
    return {
        "version": "0.15.0",
        **index(),
        "primary": summary["valid_primary"],
        "files": len(hashes()),
        "enterprise": "pending",
        "rankable": False,
    }


if __name__ == "__main__":
    output(hashes() if "--hashes" in sys.argv else verify())

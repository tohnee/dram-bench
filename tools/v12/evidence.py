"""Validate the public artifacts without downloads, hidden cases or model calls."""

import argparse
import csv
from pathlib import Path

from v9.assets import check, fetch
from v11.core import digest, output, read, require
from v11.evidence import inventory as prior

from v12 import panel, sensitivity, statistics12, timing, timing_rtl, transfer, upstream
from v12.events import MODELS, D, R

LOCK = R / "manifest.json"


def hashes():
    artifacts = [
        p
        for root in (D, R, Path("tools/v12"))
        for p in root.iterdir()
        if p.is_file() and p != LOCK
    ]
    artifacts += list(Path("tests").glob("test_*v12.py"))
    artifacts += list(
        map(
            Path,
            [
                "requirements-v12.txt",
                "vendor/ramulator2.tar.gz",
                "data/v10/assets.json",
                "data/v11/assets.json",
                "data/v11/review.csv",
                "tools/v6/seal.py",
                "tools/v7/custody.py",
                "tools/v7/panel.py",
                "tools/v8/evidence.py",
                "tools/v9/assets.py",
                "tools/v10/assets.py",
                "tools/v10/core.py",
                "tools/v10/custody.py",
                "tools/v11/refresh.py",
                "tools/v11/core.py",
                "tools/v11/evidence.py",
                *panel.fingerprint(),
            ],
        )
    )
    return {str(p): digest(p) for p in sorted(artifacts)}


def inventory():
    earlier = prior()
    with (D / "upstream.csv").open(encoding="utf-8-sig") as fp:
        rows = list(csv.DictReader(fp))
    require([r["id"] for r in rows] == earlier["pending_p1"])
    require(all(all(r.values()) and r["source"].startswith("https://") for r in rows))
    used = [r["id"] for r in rows if r["mode12"] != "待接入"]
    return {
        "reviewed": len(rows),
        "partial": used,
        "pending_p1": [r["id"] for r in rows if r["id"] not in used],
        "pending_all": earlier["pending_all"] - len(used),
    }


def verify():
    require(hashes() == read(LOCK))
    current = inventory()
    require(
        upstream.verify() == {"reviewed": 11, "partial": 3, "pending": 8}
        and current["pending_all"] == 75
    )
    p = read(panel.PLAN)
    raw = read(R / "panel.json")
    main = statistics12.analyze(raw, p)
    require(main == read(R / "statistics.json") and main["trials_scored"] == 12)
    require(sensitivity.report() == read(R / "sensitivity.json"))
    require(
        transfer.analyze(read(R / "transfer-predictions.json"))
        == read(R / "transfer.json")
    )
    bank = read(R / "bank.json")
    require(bank["modules"] == 29 and set(bank["predictions"]) == set(MODELS))
    require(
        all(
            len(row) == 29 and all(len(y) == 2 and 0 <= y[0] < y[1] < 8 for y in row)
            for row in bank["predictions"].values()
        )
    )
    dev = read(R / "device.json")
    require(
        dev["source_lock_sha256"] == digest(D / "device-assets.json")
        and not dev["confirmed_die_failure_traces"]
    )
    require(
        dev["hbm4"] == {"verified_device_sources": 0, "failures": None}
        and dev["sc25_field_aggregate"]["GH200_H100"]["gpus"] == 608
    )
    t = read(R / "timing.json")
    rtl = read(R / "timing-rtl.json")
    require(
        timing.summarize(t["rows"]) == t["summary"]
        and timing_rtl.summarize(rtl["rows"]) == rtl["summary"]
    )
    return {
        "inventory": current,
        "requests": main["requests"],
        "private_replayed": False,
        "rankable": False,
        "enterprise": "pending",
        "integrity_entries": len(hashes()),
        "timing_histories": len(t["rows"]),
        "rtl_traces": len(rtl["rows"]),
        "transfer_worlds": transfer.N,
    }


def acquire():
    (vendor,) = [x for x in read("data/v11/assets.json") if x["id"] == "X08"]
    for path, item in [
        (timing.SOURCE, vendor),
        (timing_rtl.ARCHIVE, read(timing_rtl.LOCK)),
    ]:
        fetch(path, item)
        check(path, item)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--hashes", action="store_true")
    mode.add_argument("--timing-assets", action="store_true")
    args = cli.parse_args()
    if args.timing_assets:
        acquire()
    else:
        output(hashes() if args.hashes else verify())

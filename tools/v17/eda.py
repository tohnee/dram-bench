"""Offline evidence replay, with separate, opt-in native and network modes."""

import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from v9.assets import check, fetch
from v11.core import encode, output, read, require
from v13.assets import source

from v17 import eda_axi, eda_sdc

LOCK = Path("data/v17/eda_sources.json")
ARCHIVES = Path("vault/v17/eda")
RESULT = Path("results/v17/eda.json")


def prepare(download=False):
    for name, meta in read(LOCK).items():
        (fetch if download else check)(ARCHIVES / name, meta)


def upstream(trials):
    prepare()
    runner = Path(__file__).with_name("eda_source.py").resolve()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for name in read(LOCK):
            with tarfile.open(ARCHIVES / name) as archive:
                # Skip binary databases, proprietary tool logs and unrelated trees.
                entries = []
                for m in archive:
                    if not m.isfile():
                        continue
                    sub = m.name.split("/", 1)[1]
                    if name == "PiyiHan.tgz":
                        if sub.startswith("bench_crg/iwls_crg_m/") and sub.endswith(
                            (".v", ".sv", ".spec", ".sdc")
                        ):
                            entries.append(m)
                    elif sub.startswith(("scripts/", "ecat/")) and sub.endswith(".py"):
                        entries.append(m)
                archive.extractall(root, members=entries, filter="data")

        def run(payload):
            child = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-S",
                    runner,
                    source("nangate.lib").resolve(),
                ],
                input=encode(payload),
                cwd=root,
                env={
                    "PATH": os.environ["PATH"],
                    "HOME": work,
                    **{k: v for k, v in os.environ.items() if k == "DYLD_LIBRARY_PATH"},
                },
                stdout=subprocess.PIPE,
                check=True,
                timeout=460,
            )
            return json.loads(child.stdout)

        return run(None), run(trials)


def native():
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=2) as workers:
        axi = workers.submit(eda_axi.capture)
        sdc = eda_sdc.execute()
        rows, verdicts = upstream(sdc["B061"]["trials"])
        return {
            "read": axi.result(),
            "local": sdc,
            "iwls": rows,
            "state_scorer": verdicts,
        }


def source_summary(rows):
    from v6.seal import valid

    require(len(rows) == 22 and sum(x["rtl"] for x in rows.values()) == 281)
    methods = []
    for k, r in rows.items():
        files = r["fingerprints"]
        require(len(files) == 4 + r["rtl"] and all(map(valid, files.values())))
        require(
            all(
                k + "_generated" + ext in files
                for ext in (".spec", "_tb.sv", ".sdc", "_m.sdc")
            )
        )
        crg = r["crg"]
        require(
            crg["periods"]
            and crg["observation"]["ratio_checked"] == len(crg["periods"])
        )
        require(crg["observation"]["R_rtl"] == crg["observation"]["R_exc_rtl"] == 1)
        require(
            crg["duplicate"]["duplicate_clock_names"] == 1
            and crg["duplicate"]["R_exc_rtl"] == 0.5
        )
        require(
            crg["wrong_divider"]["ratio_good"] == 0
            and crg["wrong_divider"]["R_rtl"] < 1
        )
        if r["status"] == "missing_wave":
            require(k == "usb_phy" and not r["waves"] and "scores" not in r)
            continue
        require(r["status"] == "observed" and r["waves"] and len(r["scores"]) == 2)
        methods.append(r["scores"])
    require(len(methods) == 21)
    methods_summary = []
    for cells in zip(*methods, strict=True):
        for score in cells:
            n = score["ratio_checked"]
            good = score["ratio_good"]
            require(type(n) is int and type(good) is int and 0 <= good <= n)
            cov = score["coverage"]
            ratio = good / n if n else int(cov > 0)
            require(
                0 <= cov <= 1
                and abs((0.45 * cov + 0.35 * ratio) / 0.8 - score["R_rtl"]) < 1e-8
            )
        methods_summary.append(
            {
                "checked_at_least_one_ratio": sum(
                    x["ratio_checked"] > 0 for x in cells
                ),
                "both_unit_rewards_with_ratio": sum(
                    x["ratio_checked"] > 0 and x["R_rtl"] == x["R_exc_rtl"] == 1
                    for x in cells
                ),
            }
        )
    mc = rows["mc"]
    require(mc["crg"]["periods"] == {"mc_clk_o": 2, "wb_clk_o": 4})
    require(mc["scores"][1]["ratio_good"] == 2 and mc["control"]["ratio_good"] == 1)
    a, b = mc["mapped"]["rows"]
    require(
        a["registers"] == b["registers"] and a["ns"] == [20, 40] and b["ns"] == [20, 30]
    )
    require(a["warnings"] == b["warnings"] == 0)
    return {
        "author_triples": len(rows),
        "rtl_files": 281,
        "iverilog_rtl": sum(r["elaborated"] for r in rows.values()),
        "iverilog_with_tb": sum(r["tb_elaborated"] for r in rows.values()),
        "crg_positive_controls": 22,
        "bad_ratio_detected": 22,
        "duplicate_clock_detected": 22,
        "top_wave": len(methods),
        "unresolved": ["usb_phy"],
        "generated_and_generated_m": methods_summary,
        "mc_register_counts": a["registers"],
    }


def verify(bundle=None):
    if bundle is None:
        bundle = read(RESULT)
    require(set(bundle) == {"read", "local", "iwls", "state_scorer"})
    return {
        "B006": eda_axi.compare(bundle["read"]),
        "B060": source_summary(bundle["iwls"]),
        "mux": eda_sdc.clock_summary(bundle["local"]["B060"]),
        "B061": eda_sdc.endpoint_summary(
            bundle["local"]["B061"], bundle["state_scorer"]
        ),
        "official_end_to_end": 0,
        "rankable": False,
    }


if __name__ == "__main__":
    op = sys.argv[1]
    if op == "fetch":
        prepare(True)
    elif op == "verify":
        output(verify())
    elif op == "native":
        result = native()
        verify(result)
        output(result)
    else:
        raise ValueError("Expected verify, fetch or native")

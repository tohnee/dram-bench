"""Locked field measurements and offline challenge, development only.

These inputs are public. Fold labels are separated for software evaluation,
not protection against retrieval. No hardware access or model invocation.
"""

import argparse
import json
import re
from pathlib import Path

from v9.assets import check, fetch
from v10.core import bounded, digest, output, read, require, strict_pairs, unique

from v12 import device_whea

LOCK = Path("data/v12/device-assets.json")
VAULT = Path("vault/v12/device")
VENDORS = "ABC"
PATTERNS = ("zeros", "ones", "aaaa", "5555", "hash", "hash_inv")
HARDWARE = {
    "h100_memcheck_v011": "NVIDIA H100 80GB HBM3",
    "mi300x_memcheck": "AMD Instinct MI300X VF",
}


def sources(download=False):
    paths = {}
    for item in read(LOCK):
        name = item["file"]
        require(name == Path(name).name and name not in paths)
        path = VAULT / name
        (fetch if download else check)(path, item)
        paths[name] = path
    require(
        set(paths)
        == {"dsn.pdf", "sc.pdf", "whea.zip"}
        | {base + suffix + ".jsonl" for base in HARDWARE for suffix in ("", "_inject")}
    )
    return paths


def parse_ddr(page4, page5):
    """Join DSN Tables I and III by fault mode, never by incidental row order."""

    def join(text):
        return re.sub(r"-\s*\n\s*", "-", text)

    exposures = re.findall(r"(\d+\.\d)\s+billion", page4)[:3]
    require(len(exposures) == 3)
    table1 = re.findall(
        r"([A-Za-z-]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+(No|Partial)\b",
        join(page4.split("TABLE I.")[1].split("TABLE II.")[0]),
    )
    table2 = re.search(
        r"by OD-ECC\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)", page4.split("TABLE II.")[1]
    )
    require(table2 is not None)
    table3 = re.findall(
        r"([A-Za-z-]+)\s+((?:[0-9.]+%\s*){9})",
        join(page5.split("TABLE III.")[1].split("Figure 5.")[0]),
    )
    require(len(table1) == len(table3) == 16)
    rates = unique([(name, list(map(float, row[:3]))) for name, *row in table1])
    percent = unique(
        [(name, [float(q[:-1]) for q in data.split()]) for name, data in table3]
    )
    require(set(rates) == set(percent))
    cohort = {}
    for i, vendor in enumerate(VENDORS):
        fit = [r[i] for r in rates.values()]
        types = [percent[m][3 * i : 3 * i + 3] for m in rates]
        for f, row in zip(fit, types, strict=True):
            require(bounded(f, 0, 1e9) and all(bounded(x, 0, 100) for x in row))
            require(abs(sum(row) - (100 if f else 0)) <= 0.11)
        no_od = sum(rates[name][i] for name, *_, kind in table1 if kind == "No")
        summary = float(table2.group(i + 1))
        cohort[vendor] = {
            "fit": fit,
            "permanent_proxy_fit": [
                round(f * q[2] / 100, 8) for f, q in zip(fit, types, strict=True)
            ],
            "summary": {
                "billion_device_hours": float(exposures[i]),
                "fit_sum": round(sum(fit), 4),
                "table1_od_ecc_no_fit": round(no_od, 4),
                "table2_od_ecc_no_fit": summary,
                "table1_minus_table2_fit": round(no_od - summary, 4),
                "fit_by_type": {
                    label: round(
                        sum(f * q[j] for f, q in zip(fit, types, strict=True)) / 100, 6
                    )
                    for j, label in enumerate(
                        ("likely_transient", "intermittent", "potentially_permanent")
                    )
                },
            },
        }
    return list(rates), cohort


def fold(modes, cohort, vendor):
    """Use one fold per isolated run. Predict conditional FIT, never total exposure."""
    require(vendor in cohort and set(cohort) == set(VENDORS))
    held = cohort[vendor]
    x = {
        "modes": modes,
        "train": [
            {k: row[k] for k in ("fit", "permanent_proxy_fit")}
            for name, row in cohort.items()
            if name != vendor
        ],
        "test_fit": held["fit"],
    }
    return x, held["permanent_proxy_fit"]


def pooled(x):
    # Training-only fallback for modes absent from both suppliers.
    a, b = x["train"]
    rates = [a, b]
    fallback = sum(sum(r["permanent_proxy_fit"]) for r in rates) / sum(
        sum(r["fit"]) for r in rates
    )
    p = []
    for i, test in enumerate(x["test_fit"]):
        mass = sum(row["fit"][i] for row in rates)
        share = (
            sum(row["permanent_proxy_fit"][i] for row in rates) / mass
            if mass
            else fallback
        )
        p.append(round(test * share, 8))
    return p


def score(x, y, pred):
    """Absolute error and missed permanent-proxy mass. No rounding before scoring."""
    actual, estimated = [], []
    require(len(x["test_fit"]) == len(x["modes"]) == len(y))
    for (target, p), cap in zip(strict_pairs(y, pred), x["test_fit"], strict=True):
        require(bounded(cap, 0, 1e9) and bounded(p, 0, cap) and bounded(target, 0, cap))
        actual.append(target)
        estimated.append(p)
    delta = [q - t for q, t in zip(estimated, actual, strict=True)]
    return {
        "mae_fit": round(sum(map(abs, delta)) / len(actual), 8),
        "underestimated_fit": round(sum(max(0, -d) for d in delta), 8),
        "overestimated_fit": round(sum(max(0, d) for d in delta), 8),
        "relative_l1": round(sum(map(abs, delta)) / sum(actual), 8)
        if sum(actual)
        else None,
    }


def evaluate_ddr(modes, cohort):
    metrics = {}
    for vendor in VENDORS:
        x, y = fold(modes, cohort, vendor)
        metrics[vendor] = {
            key: score(x, y, p)
            for key, p in {
                "zero": [0] * len(y),
                "pooled_share": pooled(x),
                "all_permanent": x["test_fit"],
            }.items()
        }
    return {
        "evidence": "DSN 2025 DDR5 fleet, reported per-device aggregates",
        "modes": len(modes),
        "summary": {v: cohort[v]["summary"] for v in VENDORS},
        "held_vendor": metrics,
        "macro_mae_fit": {
            k: round(sum(m[k]["mae_fit"] for m in metrics.values()) / len(metrics), 8)
            for k in metrics["A"]
        },
    }


def parse_sc(text):
    """Reconcile two different classifications of the same memory events."""
    text = " ".join(text.split())

    def match(pattern):
        m = re.search(pattern, text)
        require(m is not None)
        return tuple(map(int, m.groups()))

    rows = {
        label: match(prefix + r".*?" + end + r"\. (\d+) (\d+)\b")
        for label, prefix, end in (
            ("dbe", "XID 48 DBE Memory", "clear this error"),
            ("consecutive_sbe", "Consecutive SBEs Memory", "clear this error"),
            ("ue", "Uncorrectable ECC memory Errors Memory", "clear this error"),
            ("rre", "XID 63 RRE Memory", "remapping"),
            ("rrf", "XID 64 RRF Memory", "clear this error"),
        )
    }
    days = match(r"\(i\) (\d+) days from .*?for A100 GPUs and \(ii\) (\d+) days")
    sizes = match(
        r"(\d+) GB HBM2e on each A100 GPU, and (\d+) GB HBM3 on each H100 GPU"
    )
    counts = match(
        r"with (\d+) A100 GPUs, and in addition,.*?with (\d+) H100 96 GB GPUs"
    )
    result = {}
    for i, platform in enumerate(("A100_control", "GH200_H100")):
        r = {k: row[i] for k, row in rows.items()}
        require(r["ue"] == r["dbe"] + r["consecutive_sbe"] == r["rre"] + r["rrf"] > 0)
        hours = counts[i] * days[i] * 24
        result[platform] = {
            "gpus": counts[i],
            "days": days[i],
            "gb_per_gpu": sizes[i],
            "nominal_gpu_hours": hours,
            "events_overlapping": r,
            "mtbe_gpu_hours": round(hours / r["ue"], 2),
            "mtbe_gb_hours": round(hours * sizes[i] / r["ue"], 2),
        }
    return result


def count(n):
    require(type(n) is int and n >= 0)
    return n


def judge(m, injected):
    """Grade measured counts without relying on the upstream PASS label."""
    n = count(m["bytes_tested"])
    size = count(m["device_memory_bytes"])
    require(0 < n <= size and n % 4 == 0)
    require(
        bounded(m["coverage_fraction"], 0, 1)
        and abs(n / size - m["coverage_fraction"]) <= 0.000051
    )
    require(count(injected) in (0, 5))
    hits = bad = 0
    for p in PATTERNS:
        observed = count(m["bad_words_" + p])
        require(observed <= n // 4)
        require(count(m.get("injected_" + p, 0)) == injected)
        detected = count(
            m["injected_detected_" + p]
            if injected
            else m.get("injected_detected_" + p, 0)
        )
        require(detected <= min(observed, injected))
        hits += detected
        bad += observed
    require(type(m["counters_available"]) is bool)
    counters = None
    if m["counters_available"]:
        require(m["ecc_enabled"] is True)
        counters = {}
        for key in (
            "ecc_corrected_volatile",
            "ecc_uncorrected_volatile",
            "remapped_rows_corrected",
            "remapped_rows_uncorrected",
        ):
            delta = count(m[key + "_after"]) - count(m[key + "_before"])
            require(count(m[key + "_delta"]) == delta)
            counters[key] = delta
        for key in ("remap_pending", "remap_failure"):
            require(type(m[key]) is bool)
            counters[key] = m[key]
    else:
        require(not any(k.startswith(("ecc_", "remap")) for k in m))
    expected = injected * len(PATTERNS)
    return {
        "bytes_tested": n,
        "coverage_fraction": round(n / size, 6),
        "patterns": len(PATTERNS),
        "injected": expected,
        "detected": hits,
        "unexpected_bad_words": bad - hits,
        "ras_changes_and_flags": counters,
        "readback_pass": bad == hits == expected,
    }


def readback(path, hardware, injected):
    rows = [
        json.loads(s, object_pairs_hook=unique) for s in path.read_text().splitlines()
    ]
    require([count(r["sequenceNumber"]) for r in rows] == list(range(len(rows))))
    start = rows[1]["testRunArtifact"]["testRunStart"]
    params = start["parameters"]
    (dev,) = start["dutInfo"]["hardwareInfos"]
    require(
        dev["name"] == hardware
        and count(params["inject"]) == injected
        and count(params["passes"]) == 1
    )
    end = rows[-1]["testRunArtifact"]["testRunEnd"]
    require(end["status"] == "COMPLETE")
    pairs = []
    for row in rows:
        step = row.get("testStepArtifact", {})
        if "measurement" in step:
            m = step["measurement"]
            require(m["hardwareInfoId"] == dev["hardwareInfoId"])
            pairs.append((m["name"], m["value"]))
    measurements = unique(pairs)
    require(count(params["bytes_tested"]) == measurements["bytes_tested"])
    return {
        "hardware": hardware,
        "date_utc": rows[0]["timestamp"][:10],
        "upstream_version": start["version"],
        "upstream_result": end["result"],
        **judge(measurements, injected),
    }


def replay(download=False, vendor=None, predictions=None):
    from pypdf import PdfReader

    paths = sources(download)
    doc = PdfReader(paths["dsn.pdf"])
    modes, cohort = parse_ddr(*(doc.pages[idx].extract_text() for idx in [3, 4]))
    if vendor is not None:
        x, y = fold(modes, cohort, vendor)
        return x if predictions is None else score(x, y, read(predictions))
    require(predictions is None)
    text = " ".join(p.extract_text() for p in PdfReader(paths["sc.pdf"]).pages)
    logs = {}
    for stem, device in HARDWARE.items():
        for suffix, k in (("", 0), ("_inject", 5)):
            key = stem + suffix + ".jsonl"
            logs[key] = readback(paths[key], device, k)
    return {
        "source_lock_sha256": digest(LOCK),
        "development_only": True,
        "rankable": False,
        "enterprise": "pending",
        "ddr5": evaluate_ddr(modes, cohort),
        "ddr5_platform": device_whea.replay(paths["whea.zip"]),
        "sc25_field_aggregate": parse_sc(text),
        "hbm3_public_readback": logs,
        "hbm4": {"verified_device_sources": 0, "failures": None},
        "confirmed_die_failure_traces": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument(
        "--fold", choices=list(VENDORS), help="output a single DDR5 development fold"
    )
    parser.add_argument(
        "--predictions", type=Path, help="JSON array of 16 FIT estimates for that fold"
    )
    args = parser.parse_args()
    if args.predictions and not args.fold:
        parser.error("--predictions requires --fold")
    output(replay(args.fetch, args.fold, args.predictions))

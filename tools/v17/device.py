"""Public DDR5 trainer logs and HBM3 counter snapshots. No die-level adjudication."""

import argparse
import io
import os
import re
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

from v11.core import encode, output, read, require, sha

RESULT = Path("results/v17/device.json")
SOURCES = {
    "rdimm": (
        "https://api.github.com/repos/antmicro/rowhammer-tester/issues/190",
        "2ab0b29e749ccb43e4780e492d7af5096d590489009e5ac9f1eb230a579f0944",
    ),
    "archive": (
        "https://github.com/user-attachments/files/18037832/logs-validation.tar.gz",
        "e7dba3df1b8e79d2477b677d707783961159321b887db7bc4eacf0a98e2dd4b0",
    ),
    "issue": (
        "https://api.github.com/repos/sgl-project/sglang/issues/9151",
        "5779dca8500e2cf6622023e7ff8700873685d23649d67809050e48bf5fd3021a",
    ),
    "counters": (
        "https://api.github.com/repos/sgl-project/sglang/issues/comments/3187386411",
        "273cc880e2abc690206856c2c09b945108c782e2da0bf88a4a1add99f7b7bfa3",
    ),
    "rtl": (
        "https://api.datacite.org/dois/10.5281/zenodo.20690157",
        "33a9873877a4396f20b72f3c14780b1a1ebc46e563c9e5ec9e7b032e3ef8e66d",
    ),
}


def fetch(name):
    import requests

    url, pin = SOURCES[name]
    with requests.Session() as s:
        s.trust_env = False
        if proxy := os.getenv("HTTPS_PROXY"):
            s.proxies = {"https": proxy}
        r = s.get(url, timeout=30)
        r.raise_for_status()
        if name == "archive":
            data = r.content
        elif name == "rtl":
            data = r.json()["data"]["attributes"]["descriptions"][0][
                "description"
            ].encode()
        else:
            data = r.json()["body"].encode()
        require(sha(data) == pin)
        return data if name == "archive" else data.decode()


def classify(body):
    flags = [
        b"Initialization failed" in body,
        b"Initialization succeeded" in body,
        b"Unable to probe Etherbone server" in body,
    ]
    require(sum(flags) == 1)
    if flags[1]:
        require(b"Memtest (basic)\nOK" in body and b"Memtest (random)\nOK" in body)
        return "pass"
    return "initialization" if flags[0] else "transport"


def module_status(count):
    if count["initialization"]:
        return "fail"
    if count["transport"]:
        return "unknown"
    require(count["pass"] > 0)
    return "pass"


def logs(data):
    counts = defaultdict(Counter)
    names = set()
    flash = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as z:
        for m in z:
            if m.isdir():
                continue
            require(m.isfile() and m.name not in names and m.size < 500000)
            names.add(m.name)
            root, host, dimm, f = m.name.split("/")
            require(
                root == "logs-validation"
                and host[-3:] in ("118", "126")
                and dimm.isdigit()
                and "_dimm_" + dimm + "_" in f
            )
            if f.endswith("_flash.log"):
                flash += 1
                continue
            status = classify(z.extractfile(m).read())
            require(
                f.endswith(
                    "_memtest_" + ("SUCCESS" if status == "pass" else "FAIL") + ".log"
                )
            )
            counts[(host[-3:], dimm)][status] += 1
    return counts, flash


def rdimm(table, archive):
    declared = {}
    for line in table.splitlines():
        if "|" not in line or "GB" not in line:
            continue
        _, _, _, _, key, a, b = [s.strip() for s in line.split("|")[1:-1]]
        require(key.isdigit() and key not in declared)
        declared[key] = (a, b)
    counts, flash = logs(archive)
    require(len(declared) == 12 and len(counts) == 22)
    stages = Counter()
    pair = Counter()
    reported = Counter()
    extra_success_sessions = 0
    for k, (a, b) in declared.items():
        require(a and b)
        if b.startswith("unt."):
            require(("118", k) not in counts and ("126", k) not in counts)
            continue
        status = []
        for host, v in zip(("118", "126"), (a, b), strict=True):
            c = counts[host, k]
            stages.update(c)
            total = sum(c.values())
            success = c["pass"]
            require(total > 0)
            if v == "✔":
                require(success == total)
            else:
                require(v == f"✘ ({success}/{total})" and success < total)
            if host == "118" and success > 5:
                extra_success_sessions += 1
            status.append(module_status(c))
        pair["/".join(status)] += 1
        reported["/".join("pass" if t == "✔" else "fail" for t in (a, b))] += 1
    return {
        "listed": len(declared),
        "paired": sum(pair.values()),
        "missing": len(declared) - sum(pair.values()),
        "flash": flash,
        "attempts": sum(stages.values()),
        "by_stage": dict(stages),
        "source_pairs": dict(reported),
        "stage_pairs": dict(pair),
        "over_five_successes": extra_success_sessions,
    }


def counters(issue, text):
    require(
        "NVIDIA H100 80GB HBM3" in issue
        and "CUDA error: uncorrectable ECC error" in issue
    )
    rows = {}
    window = None
    card = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("GPU "):
            require(line not in rows)
            card = line
            rows[card] = {}
            window = None
        elif line in ("Volatile", "Aggregate"):
            require(card and line not in rows[card])
            rows[card][line] = {}
            window = line
        elif line.startswith(("DRAM Correctable", "DRAM Uncorrectable")):
            m = re.fullmatch(r"DRAM (Correctable|Uncorrectable)\s*:\s*(\d+)", line)
            require(card and window and m and m[1] not in rows[card][window])
            rows[card][window][m[1]] = int(m[2])
    require(
        len(rows) == 8
        and all(
            len(x) == 2 and all(len(y) == 2 for y in x.values()) for x in rows.values()
        )
    )
    values = [v for x in rows.values() for y in x.values() for v in y.values()]
    return {
        "gpu": len(rows),
        "software_error": True,
        "counter_cells": len(values),
        "positive_cells": sum(v > 0 for v in values),
    }


def replay():
    require("simulation-first" in fetch("rtl"))
    return {
        "DDR5": rdimm(fetch("rdimm"), fetch("archive")),
        "HBM3": counters(fetch("issue"), fetch("counters")),
        "HBM4": {"scope": "rtl_metadata_only"},
        "die_failures": dict.fromkeys(["DDR5", "HBM3", "HBM4"]),
        "enterprise": "pending",
        "rankable": False,
        "model_calls": 0,
    }


def target(d):
    z = d["DDR5"]
    h = d["HBM3"]
    return {
        "DDR5": {
            "paired": z["paired"],
            "changed_report": z["source_pairs"].get("fail/pass", 0),
            "transport": z["by_stage"]["transport"],
            "indeterminate": sum(
                n for k, n in z["stage_pairs"].items() if "unknown" in k
            ),
        },
        "HBM3": {
            "cards": h["gpu"],
            "positive_cells": h["positive_cells"],
            "root_cause": None,
        },
        "HBM4": {"physical_evidence": False},
        "die_failures": d["die_failures"],
    }


def grade(d, answer):
    truth = target(d)
    require(type(answer) is dict and set(answer) == set(truth))
    results = {}
    for k, row in truth.items():
        require(type(answer[k]) is dict and set(answer[k]) == set(row))
        results[k] = encode(row) == encode(answer[k])
    return {"sections": results, "all": all(results.values())}


def verify():
    d = read(RESULT)
    require(sha(encode(d)) == LOCK)
    truth = target(d)
    require(grade(d, truth)["all"])
    for k, bad in (
        ("DDR5", {"transport": 0}),
        ("HBM3", {"root_cause": "die"}),
        ("HBM4", {"physical_evidence": True}),
        ("die_failures", {"DDR5": 0}),
    ):
        require(not grade(d, truth | {k: truth[k] | bad})["all"])
    return {
        "paired_rdimm": d["DDR5"]["paired"],
        "attempts": d["DDR5"]["attempts"],
        "gpu": d["HBM3"]["gpu"],
        "die_failures": d["die_failures"],
        "negative_controls": 4,
        "rankable": False,
    }


LOCK = "67d7edc86f2c46a2cbba3026a2c939c5a384b3cc18c2e1ce6f135b48f7ba4c7e"

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--native", action="store_true")
    cli.add_argument("--grade", type=Path)
    args = cli.parse_args()
    report = verify()
    if args.native:
        require(encode(replay()) == encode(read(RESULT)))
    output(grade(read(RESULT), read(args.grade)) if args.grade else report)

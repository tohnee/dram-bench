"""Replay public case reports with explicit limits on closure and observability."""

import argparse
import os
import re
from datetime import datetime
from io import BytesIO
from itertools import pairwise
from pathlib import Path

from v11.core import encode, output, read, require, sha

D = Path("data/v18/device-sources.json")
R = Path("results/v18/device.json")
GITHUB = "https://api.github.com/repos/"
ASSETS = {
    "swap": GITHUB + "memtest86plus/memtest86plus/issues/603",
    "slot": GITHUB + "openzfs/zfs/issues/15745",
    "runtime": GITHUB + "knaw-huc/loghi/issues/43",
    "star": GITHUB + "StarHPC/Issues/issues/7",
    "crash": "https://github.com/user-attachments/files/18748950/hs_err_pid1.log",
    "vehicle": "https://semiconductor.samsung.com/news-events/tech-blog/samsung-hbm4-36gb-mtv/",
    "sc": "https://saurabhjha.one/pubs/SC2025/paper.pdf",
}
PARTS = ("DDR5", "HBM3", "HBM4")


def projection(issue, comments, events):
    """Keep only what is read. Compare accounts, never publish identities."""
    require(issue["state"] == "closed" and issue["comments"] == len(comments))
    require(len({c["id"] for c in comments}) == len(comments))
    require(all(c["issue_url"] == issue["url"] for c in comments))
    terminal = [x for x in events if x["event"] in {"closed", "reopened"}]
    require(len(terminal) == 1 and terminal[0]["event"] == "closed")
    require(terminal[0]["actor"]["id"] == issue["closed_by"]["id"])
    return {
        "closed_event": terminal[0]["created_at"],
        "body": issue["body"],
        "created_at": issue["created_at"],
        "closed_at": issue["closed_at"],
        "reason": issue["state_reason"],
        "reporter_closed": issue["user"]["id"] == issue["closed_by"]["id"],
        "comments": [
            {
                "id": c["id"],
                "same_reporter": c["user"]["id"] == issue["user"]["id"],
                "body": c["body"],
                "created_at": c["created_at"],
                "updated_at": c["updated_at"],
            }
            for c in comments
        ],
    }


def prototype(text):
    ps = re.findall(r"<p>(.*?)</p>", text, re.DOTALL)
    lines = [
        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", p)).strip()
        for p in ps
        if "Mechanical Test Vehicle (MTV)" in p
        or "fully functional prototype" in p
        or "2,048 I/O bus" in p
    ]
    require(len(lines) == 3)
    return "\n".join(lines)


def fingerprint(name, value):
    if name in ("sc", "crash"):
        return sha(value)
    return sha(encode(value))


def fetch():
    import requests

    pins = read(D)
    require(pins.keys() == ASSETS.keys())
    values = {}
    with requests.Session() as s:
        s.trust_env = False
        if proxy := os.getenv("HTTPS_PROXY"):
            s.proxies = {"https": proxy}

        def get(url):
            r = s.get(url, timeout=30)
            r.raise_for_status()
            return r

        for name, url in ASSETS.items():
            r = get(url)
            if url.startswith(GITHUB):
                issue = r.json()
                require(issue["url"] == url)
                events = get(url + "/events")
                require("next" not in events.links)
                value = projection(issue, get(url + "/comments").json(), events.json())
            elif name == "vehicle":
                value = prototype(r.content.decode("utf-8"))
            else:
                value = r.content
            require(pins[name] == {"url": url, "sha256": fingerprint(name, value)})
            values[name] = value
    return values


def instant(stamp):
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp))
    return datetime.fromisoformat(stamp)


def closure(a):
    start, end = instant(a["created_at"]), instant(a["closed_at"])
    event = instant(a["closed_event"])
    require(start < min(end, event))
    times = []
    for c in a["comments"]:
        write, edit = instant(c["created_at"]), instant(c["updated_at"])
        require(start <= write <= edit)
        times.append(edit)
    return {
        "open_to_close_s": int((end - start).total_seconds()),
        "reporter_closed": a["reporter_closed"],
        "state_reason": a["reason"],
        "comments": len(times),
        "event_minus_close_s": int((event - end).total_seconds()),
        "not_strictly_prior": sum(t >= min(end, event) for t in times),
    }


def reply(a, key):
    items = [x for x in a["comments"] if x["id"] == key]
    require(len(items) == 1)
    c = items[0]
    # An edited comment becomes available at its last edit, not first publication.
    lag = int((instant(c["updated_at"]) - instant(a["closed_at"])).total_seconds())
    return c["body"], c["same_reporter"], lag


def prior(a, lag):
    return lag < min(
        0, int((instant(a["closed_event"]) - instant(a["closed_at"])).total_seconds())
    )


def swap(a):
    body = a["body"]
    require("DDR5 SODIMM" in body and "problem to move to the other laptop" in body)
    require("memtest86+" in body and "tests pass" in body and "same model" in body)
    parts = re.findall(r"M425R2GA3PB0-(\w+) \((\d{4}-W\d\d)\)", body.replace("**", ""))
    require(len(parts) == 2 and len(set(parts)) == 2)
    hours = int(re.search(r"running for (\d+) hours", body)[1])
    workload = int(re.search(r"approx (\d+) minutes on average", body)[1])
    return closure(a) | {
        "reported_test_hours": hours,
        "approx_lockup_min": workload,
        "follows_module_reported": True,
        "distinct_week_codes": len({w for _, w in parts}),
        "production_lots": None,
    }


def slot(a):
    require("128GB DDR5" in a["body"])
    text, same, lag = reply(a, 1881982253)
    require("memtest86 and it failed" in text and "seated in  another slot" in text)
    require(
        "subsequent memory tests" in text
        and "passed" in text
        and "BIOS settings" in text
    )
    return closure(a) | {
        "test_result_reporter": same,
        "test_report_minus_close_s": lag,
        "test_transition_at_close": "fail_to_pass" if prior(a, lag) else None,
        "later_snapshot": "fail_to_pass",
        "training_root_confirmed": None,
    }


def runtime(a, crash):
    body = a["body"]
    require(
        ASSETS["crash"] in body and "DDR5 DRAM" in body and "replaced the RAM" in body
    )
    # Join the crash artifact to the report rather than counting another failure.
    sig = re.findall(r"^#  SIGSEGV .*", crash.decode(), re.MULTILINE)
    require(len(sig) == 1 and sig[0].strip() in body)
    patch, same, lag = reply(a, 2668017307)
    confirm, reporter, when = reply(a, 2697238305)
    require(not same and reporter and lag < when <= 0 and "2.2.9" in patch)
    run = re.search(r"(\d+)\+ hours with 2\.2\.9 without crashing", confirm)
    require(run)
    return closure(a) | {
        "crash_artifacts_matched": len(sig),
        "reported_runtime_lower_h": int(run[1]),
        "runtime_before_close_h": int(run[1]) if prior(a, when) else None,
        "release_to_report_s": when - lag,
        "different_reporter_and_patch_author": True,
    }


def star(a):
    body = a["body"]
    text, same, lag = reply(a, 2640615878)
    require("after upgrading Nvidia driver" in text and "device='cuda:0'" in text)
    require(
        "Python 3.9" in text
        and "Python 3.10" in body
        and "2.0.1" in body
        and "2.6.0" in text
    )
    counts = []
    for src in [body, text]:
        sizes = re.findall(r"H100 80GB HBM3'.*total_memory=(\d+)MB", src)
        require(len(sizes) == 1)
        counts.append(int(sizes[0]))
    # The initial problem statement also quotes the exception without a traceback.
    return closure(a) | {
        "runtime_tracebacks": len(
            re.findall(
                "^RuntimeError: CUDA error: uncorrectable ECC", body, re.MULTILINE
            )
        ),
        "reporter_retested": same,
        "retest_strictly_prior": prior(a, lag),
        "retest_report_minus_close_s": lag,
        "runtime_delta_mb": counts[1] - counts[0],
        "same_gpu_confirmed": None,
        "driver_only": False,
    }


def vehicle(text):
    require("Mechanical Test Vehicle" in text and "fully functional prototype" in text)
    return {
        "high": int(re.search(r"(\d+)-high 3D", text)[1]),
        "capacity_gb": int(re.search(r"HBM4 (\d+)GB", text)[1]),
        "io": int(re.search(r"([\d,]+) I/O bus", text)[1].replace(",", "")),
        "scope": "package_prototype",
        "closed_die_count": None,
    }


def incident(text, code):
    """Read a specific, published log excerpt. Clocks are unzoned in this source."""
    stamps = [
        datetime.fromisoformat(x)
        for x in re.findall(r"\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\]", text)
    ]
    jobs = re.findall(r"JobId=(\d+)", text)
    nodes = re.findall(r"\bgh\d+\b", text)
    require(len(jobs) == 2 and jobs[0] == jobs[1] and "ExitStatus=1" in text)
    require(len(nodes) >= 2 and len(set(nodes)) == 1)
    require(re.findall(r"ErrorCode=XID (\d+)", text) == [str(code)])
    require(all(x < y for x, y in pairwise(stamps)))
    if code == 48:
        require(
            len(stamps) == 4 and "framebuffer" in text and "reaccepting jobs" in text
        )
        terminal = "new_job"
    else:
        require(
            code == 94
            and len(stamps) == 5
            and "Contained ECC: SM" in text
            and "rebooted" in text
        )
        terminal = "reboot"
    return (
        nodes[0],
        stamps[1],
        {
            "xid": code,
            "framebuffer_explicit": "framebuffer" in text,
            "job_start_to_error_s": int((stamps[1] - stamps[0]).total_seconds()),
            "error_to_job_failure_s": int((stamps[2] - stamps[1]).total_seconds()),
            "recovery_observation": terminal,
            "job_failure_to_observation_s": int(
                (stamps[-1] - stamps[2]).total_seconds()
            ),
            "pre_error_warning_s": None,
        },
    )


def timing(rows):
    require([r["xid"] for _, _, r in rows] == [48, 94])
    require(rows[0][1] < rows[1][1])
    return {
        "node_count": len({n for n, _, _ in rows}),
        "separation_s": int((rows[1][1] - rows[0][1]).total_seconds()),
        "incidents": [r for _, _, r in rows],
        "finish_before_job_failure": {
            str(delay): sum(delay < r["error_to_job_failure_s"] for _, _, r in rows)
            for delay in [0, 7, 10, 11, 60]
        },
    }


def sc(raw):
    from pypdf import PdfReader

    doc = PdfReader(BytesIO(raw))
    text = "\n".join(p.extract_text() for p in doc.pages[:8])
    text = re.sub(r"\s+", " ", text).replace("2024-11- ", "2024-11-")
    require("96 GB HBM3 on each H100 GPU" in text)
    markers = [
        (
            "Uncorrectable Double-bit Memory Error Caused User Job Failure on H100",
            "Figure 1:",
            48,
        ),
        (
            "Incident 2: Contained Uncorrectable Error Caused User Job Failure on H100",
            "Figure 8:",
            94,
        ),
    ]
    rows = []
    for start, end, code in markers:
        require(text.count(start) == 1)
        part, marker, _ = text.split(start)[1].partition(end)
        require(marker)
        rows.append(incident(part, code))
    return timing(rows)


def replay(values):
    return {
        "DDR5": {
            "swap": swap(values["swap"]),
            "slot": slot(values["slot"]),
            "runtime": runtime(values["runtime"], values["crash"]),
        },
        "HBM3": {
            "star": star(values["star"]),
            "sc": sc(values["sc"]),
        },
        "HBM4": vehicle(values["vehicle"]),
        "adjudicated_die_failures": dict.fromkeys(PARTS),
        "enterprise": "pending",
        "model_calls": 0,
        "rankable": False,
    }


def target(d):
    a, b = d["DDR5"], d["HBM3"]
    return {
        "clocks": {
            name: {k: ticket[k] for k in ("event_minus_close_s", "not_strictly_prior")}
            for name, ticket in (a | {"star": b["star"]}).items()
        },
        "swap": {
            k: a["swap"][k]
            for k in (
                "follows_module_reported",
                "distinct_week_codes",
                "state_reason",
                "production_lots",
            )
        },
        "slot": {
            k: a["slot"][k]
            for k in (
                "test_report_minus_close_s",
                "test_transition_at_close",
                "later_snapshot",
                "training_root_confirmed",
            )
        },
        "runtime": {
            k: a["runtime"][k]
            for k in (
                "crash_artifacts_matched",
                "reported_runtime_lower_h",
                "runtime_before_close_h",
                "different_reporter_and_patch_author",
            )
        },
        "star": {
            k: b["star"][k]
            for k in (
                "runtime_tracebacks",
                "retest_report_minus_close_s",
                "retest_strictly_prior",
                "reporter_retested",
                "runtime_delta_mb",
                "same_gpu_confirmed",
                "driver_only",
            )
        },
        "sc": b["sc"],
        "vehicle": d["HBM4"],
        "adjudicated_die_failures": d["adjudicated_die_failures"],
    }


def form(d):
    """An empty answer sheet. Use a non-answer marker, since null is meaningful."""

    def blank(x):
        if isinstance(x, dict):
            return {k: blank(v) for k, v in x.items()}
        if isinstance(x, list):
            return [blank(v) for v in x]
        return "?"

    return blank(target(d))


def grade(d, answer):
    truth = target(d)
    require(type(answer) is dict and set(answer) == set(truth))
    bits = {}
    for k, fields in truth.items():
        x = answer[k]
        require(type(x) is dict and set(x) == set(fields))
        bits[k] = encode(x) == encode(fields)
    return {"sections": bits, "all": all(bits.values())}


def verify():
    data = read(R)
    require(sha(encode([read(D), data])) == LOCK)
    correct = target(data)
    require(grade(data, correct)["all"])
    controls = {
        "clocks": {"runtime": {"event_minus_close_s": 0, "not_strictly_prior": 0}},
        "swap": {"production_lots": 2},
        "slot": {"test_transition_at_close": "fail_to_pass"},
        "runtime": {"crash_artifacts_matched": 2},
        "star": {"driver_only": True},
        "sc": {"node_count": 2},
        "vehicle": {"closed_die_count": 12},
        "adjudicated_die_failures": {"HBM3": 2},
    }
    for k, bad in controls.items():
        response = correct | {k: correct[k] | bad}
        require(not grade(data, response)["all"])
    papers = data["HBM3"]["sc"]
    return {
        "closed_public_issues": len(data["DDR5"]) + 1,
        "disagreeing_clocks": sum(
            x["event_minus_close_s"] != 0 for x in correct["clocks"].values()
        ),
        "reused_sc_node_count": papers["node_count"],
        "error_to_job_failure_s": [
            x["error_to_job_failure_s"] for x in papers["incidents"]
        ],
        "adjudicated_die_failures": data["adjudicated_die_failures"],
        "negative_controls": len(controls),
        "enterprise": data["enterprise"],
        "rankable": False,
    }


LOCK = "5027906c2ec53cf27ba029e23c2ba692414a8120a0da38a7020c96488a831474"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--grade", type=Path)
    mode.add_argument("--form", action="store_true")
    args = p.parse_args()
    report = verify()
    if args.native:
        require(encode(replay(fetch())) == encode(read(R)))
    if args.grade:
        output(grade(read(R), read(args.grade)))
    elif args.form:
        output(form(read(R)))
    else:
        output(report)

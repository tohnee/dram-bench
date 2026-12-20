"""Explicit, offline entry points for public packages and the two existing DRAM tracks."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import native
from . import source as s
from .source import DATA, SI, V, dram, load, need, save, seal


def frozen():
    s.preflight()
    inventory = s.inventory()
    need(inventory == load(DATA / "catalog.json"), "upstream drift")
    return s.bank()


def suite():
    return {
        "v": "0.20.0",
        "public": {
            "silicon": 94,
            "cvdp_candidate": 517,
            "chipagents_verified": 653,
            "cvdp_additional": {"heavy": 75, "commercial": 280},
            "overlapping_cvdp_ids": 394,
            "drambench": {"families": 9, "constructors": 10, "model_tasks": None},
        },
        "specialist": {
            "lanes": ["foundation", "theory", "engineering", "timing", "first"],
            "origin": "local",
        },
        "field": {
            "status": "pending",
            "production_allowed": False,
            "jedec_coverage": None,
        },
        "aggregate_score": None,
    }


def profile_inputs():
    from v19 import entry

    return {k: entry.packet(k, "challenge")["pin"] for k in ("theory", "engineering")}


def timing():
    """Local prediction task on disclosed stock nets; omit conflicting and extension probes."""
    lock = load(dram.LOCK)
    report = load(dram.REPORT)
    dram.verify(lock, report)
    groups = []
    labels = {}
    for r in report["rows"]:
        name = r["id"].split("/")[0]
        if (
            name not in lock["profiles"]
            or r["expected"] is None
            or r["expected"] != r["observed"]
        ):
            continue
        group = {k: r[k] for k in ("id", "prefix", "query", "ticks")}
        groups.append(group)
        labels[r["id"]] = r["observed"]
    q = {
        "revision": report["revision"],
        "type": "local_public_trace_prediction",
        "instruction": "For each fresh stock DRAMpyML net, fire prefix commands and predict whether query can fire at each tick. Submit JSON mapping every id to a boolean array. Tests are independent across ticks.",
        "profiles": {k: v["spec"] for k, v in lock["profiles"].items()},
        "tasks": groups,
    }
    return dict(q, pin=seal(q)), labels


def trace_grade(answers, pin):
    q, labels = timing()
    need(
        q["pin"] == pin and type(answers) == dict and answers.keys() == labels.keys(),
        "trace submission set",
    )
    early = late = 0
    by_family = {}
    for key, y in labels.items():
        observed = answers[key]
        need(
            type(observed) == list
            and len(observed) == len(y)
            and all(type(r) == bool for r in observed),
            "trace response type",
        )
        early += sum(a and not b for a, b in zip(observed, y, strict=True))
        late += sum(b and not a for a, b in zip(observed, y, strict=True))
        counts = by_family.setdefault(key.split("/")[0], [0, 0])
        counts[0] += observed == y
        counts[1] += 1
    return {
        "unit": "trace",
        "matched": sum(a for a, b in by_family.values()),
        "traces": len(labels),
        "points": sum(map(len, labels.values())),
        "false_allow": early,
        "false_reject": late,
        "by_constructor": by_family,
        "official_model_score": None,
        "jedec_coverage": None,
    }


def si_control(dest, jobs):
    """Full native SI oracle and unmodified starter. Never handle agent output here."""
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    env = native.machine(dest)
    env["PATH"] = (
        str(Path(env["SILICONBENCH_TOOLS"]) / "verilator-v5.038/bin")
        + os.pathsep
        + env["PATH"]
    )
    for mode in ("oracle", "starter"):
        path = dest / (mode + ".json")
        p = subprocess.run(
            [
                sys.executable,
                "-u",
                SI / "scripts/run_harbor_eval.py",
                "--mode",
                mode,
                "--workers",
                str(jobs),
                "--output",
                path,
            ],
            env=env,
            check=False,
            stdout=sys.stderr,
        )
        if not path.exists():
            raise RuntimeError(f"upstream verifier exited {p.returncode}")
        need(load(path)["total_tasks"] == 94)


def qualified(oracle, starter):
    return (
        oracle["passed"] is True
        and starter["passed"] is False
        and starter["stage"] not in ("grader_error", "unknown", "error")
        and starter["verdict"] == "FAIL"
        and starter["seed_reports"] > 0
    )


def check_silicon(oracle, starter, index):
    records = {}
    for mode, report in [("oracle", oracle), ("starter", starter)]:
        need(
            report["mode"] == mode
            and report["total_tasks"] == len(report["results"]) == 94
        )
        seen = set()
        for row in report["results"]:
            key = "silicon/" + row["task_id"]
            need(
                key in index
                and key not in seen
                and row["verdict"] in ("FAIL", "PASS", "TIMEOUT"),
                "SI duplicate or unknown verdict",
            )
            seen.add(key)
            passed = row["verdict"] == "PASS"
            need(row["reward"] == int(passed))
            if passed:
                need(
                    len(row.get("seed_results", [])) == len(index[key]["seeds"])
                    and all(r["verdict"] == "PASS" for r in row["seed_results"]),
                    "missing SI seeds",
                )
            records.setdefault(key, {"id": key, "control": "paired"})[mode] = {
                "stage": row.get("stage", "complete" if passed else "unknown"),
                "passed": passed,
                "seed_reports": len(row.get("seed_results", [])),
                "seed_ids": native.seed_ids(row, index[key]["seeds"]),
                "verdict": row["verdict"],
                "receipt": seal(row),
            }
        need(sum(records[k][mode]["passed"] for k in seen) == report["passed_tasks"])
    for record in records.values():
        record["status"] = (
            "paired" if qualified(record["oracle"], record["starter"]) else "review"
        )
    return records


def stage_native(card, answer, dest):
    """Official --answers replay files for an isolated Docker machine. No reference answers."""
    kind, _, x = card
    need(kind == "code", "--answers only supports non-repository code here")
    dest = dest.resolve()
    need(not dest.exists(), "new target required")
    paths = s.targets(card)
    need(
        type(answer) == dict
        and set(answer) == set(paths)
        and all(type(v) == str for v in answer.values()),
        "supply every output",
    )
    dest.mkdir(mode=0o700, parents=True)
    record = {x["id"]: {"input": s.public(card)["context"], "output": answer}}
    for name, data in [("answers", record), ("dataset", x)]:
        (dest / (name + ".jsonl")).write_text(json.dumps(data) + "\n")
    s.nv()
    from src.answers import load_answers

    load_answers(dest / "answers.jsonl", {x["id"]: x})
    return {
        "native_argv": [
            sys.executable,
            str(V / "nv/run_benchmark.py"),
            "-f",
            str(dest / "dataset.jsonl"),
            "--answers",
            str(dest / "answers.jsonl"),
            "-p",
            str(dest / "new-work"),
        ],
        "upstream_answers_validated": True,
        "executed": False,
    }


def grade(card, body):
    """Replay a local first answer without trusting externally supplied verdicts."""
    try:
        r = native.evaluate(card, body)
        r.pop("detail", None)
        if r["status"] == "compile_error":
            r["passed"] = None
        return r
    except native.Blocked as exc:
        return {"status": str(exc), "passed": None}


def dispatch(action, lane, split="dev", answers=None, pin=None):
    from v19 import entry

    if lane == "timing":
        return timing()[0] if action == "export" else trace_grade(load(answers), pin)
    need(lane in entry.LANES)
    if action == "export":
        return entry.packet(lane, split)
    return entry.evaluate(lane, entry.parse(answers.read_bytes()), pin, split)


def validation(dst):
    """All native input formats, including Docker fallback file contracts, no model call."""
    s.nv()
    from src.answers import load_answers

    items = s.bank()
    checked = {}
    for k, card in items.items():
        kind, _n, x = card
        if kind != "code":
            continue
        data = s.public(card)
        # Synthetic file maps exercise only the official input parser.
        paths = s.targets(card)
        template = {
            x["id"]: {"input": data["context"], "output": {p: "" for p in paths}}
        }
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "answers.jsonl"
            a.write_text(json.dumps(template) + "\n")
            try:
                load_answers(a, {x["id"]: x})
                checked[k] = True
            except ValueError:
                checked[k] = False
    save(dst, checked)
    return {
        "parser_accepted": sum(checked.values()),
        "attempted": len(checked),
        "model_score": None,
    }

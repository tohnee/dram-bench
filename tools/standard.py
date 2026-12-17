"""Public evidence audit and local-only DRAM standard traceability."""

import argparse
import csv
import json
import os
from collections import Counter
from pathlib import Path

from v4.panel import check, digest, read, strict
from v5 import compliance as gate
from v5 import study as s

ROOT = Path(__file__).resolve().parents[1]


def fingerprints():
    paths = [
        Path("tools/standard.py"),
        Path("tools/box.py"),
        Path("data/dram72.jsonl"),
        Path("tools/v3/dram.py"),
        Path("vendor/ramulator2.tar.gz"),
        Path("vendor/DRAMBench.tar.gz"),
    ]
    for root in [Path("tools/v5"), s.D, s.R]:
        paths.extend(
            p
            for p in root.rglob("*")
            if p.is_file()
            and "__pycache__" not in p.parts
            and p.name != "checksums.json"
        )
    return {str(p): s.sha(p) for p in sorted(paths)}


def audit():
    lock = read(s.R / "checksums.json")
    check(lock == fingerprints(), "changed or missing v5 evidence")
    manifest = read(s.D / "standards.json")
    check(
        manifest["reviewed_baselines"] == 0
        and manifest["applicable_clause_count"] is None
        and manifest["verified_clause_fraction"] is None,
        "missing standards cannot become a percentage",
    )
    external = read(s.D / "external.json")
    check(len({x["name"] for x in external}) == len(external) == 7, "missing review")
    check(
        all(not x["pooled"] and x["official_model_score"] is None for x in external),
        "incompatible scores",
    )
    for name, m in [("timing", s.timing), ("lineage", s.lineage)]:
        check(m.audit() == read(s.R / (name + ".json")), "control drift")
    trial = s.score(s.R / "pilot", s.MODEL)
    check(digest(trial) == digest(read(s.R / "regrade.json")), "grade drift")
    monitor, sub = read(s.R / "monitor.json"), read(s.R / "submission.json")
    for k in ("task", "task_sha256", "seed", "stimulus_sha256", "clock_ps", "checks"):
        check(sub[k] == monitor[k], "DV controls differ from pilot")
    check(
        sub["task_sha256"] == s.sha(s.D / "monitor-task.md")
        and sub["submission"]["sha256"] == s.sha(s.R / "pilot/window_monitor.sv"),
        "DV files drift",
    )
    ram = read(s.R / "ramulator.json")
    with (s.R / "ramulator.csv").open() as f:
        data = list(csv.DictReader(f))
    keys = {(r["family"], r["organization"], r["speed"]) for r in data}
    check(len(keys) == len(data) == ram["configurations"], "configuration count")
    check(
        len(keys | {tuple(x[:3]) for x in ram["exceptions"]}) == 914,
        "missing combination",
    )
    check(dict(Counter(r["family"] for r in data)) == ram["families"], "family drift")
    for op, histogram in ram["observed_timing_and_ready"].items():
        check(
            Counter(r[op + "_timing"] + "/" + r[op + "_ready"] for r in data)
            == histogram,
            "tick drift",
        )
    net = read(s.R / "dram-native.json")
    matched = ram["matched_ddr4"]["rows"]
    upstream = {x["id"]: x for x in net["rows"]}
    conflicts = {}
    for tag, row in matched.items():
        other = upstream[tag]
        check(
            all(row[k] == other[k] for k in ("query", "prefix", "ticks")),
            "mismatched trace",
        )
        times = [
            t
            for t, a, b in zip(
                row["ticks"], row["observed"], other["observed"], strict=True
            )
            if a != b
        ]
        if times:
            conflicts[tag] = times
    check(
        len(matched) == 7
        and conflicts
        == {"ddr4/all-precharge": [1, 31], "ddr4/other-group-activate": [1, 3]},
        "DDR4 differential drift",
    )
    si = read(s.R / "silicon.json")
    cv = read(s.R / "cvdp.json")
    chip = read(s.R / "chip.json")
    prev = [strict(line) for line in Path("data/dram72.jsonl").read_text().splitlines()]
    from v3.dram import TASKS

    return dict(
        version="0.5.0",
        integrity_files=len(lock),
        standard_clause_denominator=None,
        certified_jedec_coverage=None,
        reviewed_standards=0,
        external_reviews=len(external),
        previous=dict(
            d10_public=sum(
                x["group"] == "standards_interfaces_compliance" for x in prev
            ),
            ddr3_groups=len(TASKS),
            ddr3_queries=sum(len(q) for _, q in TASKS.values()),
        ),
        drampyml=dict(
            families=net["public_families"],
            groups=net["diagnostic_groups"],
            **net["counts"],
        ),
        matched_ddr4=dict(
            points=sum(len(x["ticks"]) for x in matched.values()),
            disagreements=conflicts,
        ),
        ramulator=dict(
            upstream_test_count=sum(ram["upstream_tests_passed"].values()),
            configurations=len(data),
            unresolved=len(ram["exceptions"]),
            model_families=len(ram["families"]),
        ),
        guardrails=dict(
            siliconbench=Counter(r["state"] for r in si["rows"]),
            cvdp_shared=cv["audit"]["chipagents_verified"][
                "shared_cvdp_ids_with_mercor_candidate"
            ],
            build_a_chip_official_executed=chip["build_a_chip_bench"][
                "official_tasks_run"
            ],
        ),
        session_pilot={
            **{k: [v["passed"], v["total"]] for k, v in trial["results"].items()},
            "archived_sv_pass": sub["submission"]["passed"],
        },
        reran_native_tools=False,
        eligible_for_benchmark_gold=False,
        production_authorized=False,
    )


def main():
    cwd = Path.cwd()
    os.chdir(ROOT)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("audit")
    for k in ("export", "score", "dpb", "evalforge", "demo", "freeze", "review"):
        p = sub.add_parser(k)
        p.add_argument("path", type=lambda f: cwd / f)
        if k == "review":
            p.add_argument("--digest", required=True)
            p.add_argument("--pins", nargs=2, default=[])
        if k == "score":
            p.add_argument("--model", required=True)
        if k == "evalforge":
            p.add_argument("--model", default=s.MODEL)
            p.add_argument("--answers", type=lambda f: cwd / f, default=s.R / "pilot")
    args = parser.parse_args()
    c = args.cmd
    if c == "audit":
        result = audit()
    elif c == "export":
        check(not args.path.exists(), "new directory required")
        result = dict(assignment=s.assignment(args.path))
    elif c == "score":
        result = s.score(args.path, args.model)
    elif c == "dpb":
        result = s.overlay(args.path)
    elif c == "evalforge":
        check(
            (args.model == s.MODEL)
            == (args.answers.resolve() == (s.R / "pilot").resolve()),
            "use a separate model label",
        )
        result = s.evalforge(args.path, args.answers, args.model)
    elif c == "demo":
        result = gate.demo(args.path)
    elif c == "freeze":
        result = dict(plan_sha256=digest(gate.inventory(args.path)[0]))
    elif c == "review":
        result = gate.review(args.path, args.digest, args.pins)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    if c == "review" and not result["declared_scope_replay_complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

"""Offline verification does not need provider access, a private ledger, EDA tools or network."""

import csv
import io
import json
from collections import Counter

from v20.source import ROOT, digest, load, need, save, unique

from . import evidence, external, score
from .plan import DATA, OUT, SLOTS

TABLES = ("attempts", "generation", "versions", "caps")
MANIFEST = OUT / "manifest.json"


def records(name):
    return [
        json.loads(s, object_pairs_hook=unique, parse_constant=lambda s: need(False))
        for s in (OUT / (name + ".jsonl")).read_text().splitlines()
    ]


def write(name, rows):
    lines = [
        json.dumps(
            r,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        for r in rows
    ]
    (OUT / (name + ".jsonl")).write_text("\n".join(lines) + "\n")


# File line, published parameter, signed offset in tCK. Only the nine
# specific one-command conflicts inspected against the pinned DRAMpyML.
RULES = {
    "2bc1e2a3": (273, "tRAS", 2),
    "5ab3e8a9": (378, "tRFC", -1),
    "88cca334": (348, "tRAS", 1),
    "91e849fc": (411, "tXS", 0),
    "99b16f00": (322, "tRFCab", -2),
    "b415eff8": (317, "tRAS", 1),
    "cd02c661": (291, "tRAS", 2),
    "d942bbc2": (318, "tRCDRD", 1),
    "ddf5759f": (319, "tRCDWR", 1),
}


def timing_table(attempts):
    labels = load(ROOT / "data/v20/boundaries.json")
    values = {
        x["slot"]: json.loads(x["submission"])
        for x in attempts
        if x["mode"] == "extended" and x["job"] == "first-all"
    }
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(
        [
            "id",
            "constructor",
            "after",
            "reference",
            *SLOTS,
            "common_error",
            "parameter",
            "offset_tCK",
            "standards_line",
        ]
    )
    mistakes = set()
    for key, ref in sorted(labels["labels"].items()):
        answers = [values[k][key] for k in SLOTS]
        missed = all(v != ref for v in answers)
        if missed:
            mistakes.add(key)
        line, rule, offset = RULES.get(key, ("", "", ""))
        w.writerow(
            [
                key,
                labels["devices"][key],
                labels["after"][key],
                ref,
                *answers,
                int(missed),
                rule,
                offset,
                line,
            ]
        )
    need(mistakes == RULES.keys(), "review source annotations for changed predictions")
    return buf.getvalue()


def validate_sources():
    from v20 import boundary
    from v20.source import V

    q = boundary.packet()
    need(load(DATA / "index.json") == evidence.index())
    labels = load(ROOT / "data/v20/boundaries.json")
    for t in q["tasks"]:
        k = t["id"]
        if k not in RULES:
            continue
        device = t["device"]
        p = q["parameters"][device]
        n, r, offset = RULES[k]
        line = (
            (V / f"dram/drampyml/standards/{device}.py").read_text().splitlines()[n - 1]
        )
        need(
            len(t["prefix"]) == 1
            and t["query"] in line
            and t["prefix"][0][1] in line
            and "p." + r in line
        )
        need(labels["labels"][k] == t["after"] + p[r] + p["tCK"] * offset)
    return {"validated_source_lines": len(RULES), "packets": len(q["tasks"])}


def summary():
    old = records("generation")
    attempts = records("attempts")
    stats = score.paper(attempts)
    remaining = [x for x in attempts if x["status"] in ("unaccepted", "unsent")]
    missing = {
        mode: [x["job"] for x in remaining if x["mode"] == mode]
        for mode in evidence.PLANS
    }
    controls = external.caps_report(old, records("caps"))
    generations = {
        s: dict(
            Counter(
                x["status"] for x in attempts if x["slot"] == s and x["origin"] == "v21"
            )
        )
        for s in SLOTS
    }
    edge = load(OUT / "edge.json")
    source = {r["id"]: r for r in old}
    from .edge import TB

    need(
        edge["probe"] == digest(TB)
        and edge["official_score"] is None
        and len(edge["rows"]) == 2
    )
    for sample in edge["rows"]:
        need(sample["answer"] == source[sample["id"]]["answer"])
    return {
        "version": "0.21.0",
        "schema": "dram-bench.v21.report.1",
        "models": SLOTS,
        "collection_complete": not remaining,
        "pending_kimi": missing,
        "pending_count": len(remaining),
        "new_attempts": generations,
        "old_astra": 2,
        "rounds": stats,
        "external": external.verify(old, records("versions")),
        "cap_experiment": controls,
        "official_drambench": None,
        "jedec_coverage": None,
        "rankable": False,
        "enterprise": "pending",
        "production_allowed": False,
    }


def manifest():
    paths = [
        *DATA.glob("*.json"),
        *(ROOT / "tools/v21").glob("*.py"),
        ROOT / "tests/test_v21.py",
        ROOT / "data/v20/boundaries.json",
        ROOT / "data/v20/catalog.json",
        ROOT / "data/v20/twins.json",
        ROOT / "results/v20/first.json",
        ROOT / "results/v20/timing.json",
        ROOT / "results/v20/manifest.json",
        ROOT / "data/v19/contract.txt",
        ROOT / "results/v5/dram-native.json",
        *(OUT / f"{n}.jsonl" for n in TABLES),
        OUT / "summary.json",
        OUT / "first.csv",
        OUT / "edge.json",
    ]
    return {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in sorted(paths)}


def check():
    need(manifest() == load(MANIFEST), "artifact mismatch")
    need(timing_table(records("attempts")) == (OUT / "first.csv").read_text())
    stats = summary()
    need(stats == load(OUT / "summary.json"), "summary mismatch")
    return overview(stats)


def overview(stats):
    return {
        "version": stats["version"],
        "new": stats["new_attempts"],
        "pending": stats["pending_count"],
        "first": {
            s: m["exact"]
            for s, m in stats["rounds"]["extended"]["first-all"]["models"].items()
        },
        "historical": stats["external"]["generation"],
        "cap": stats["cap_experiment"]["arms"],
        "unresolved": stats["external"]["unresolved"],
        "enterprise": stats["enterprise"],
    }


def publish(home, folder, replay, grades, allow_pending=False):
    validate_sources()
    old, versions = external.snapshot(home.parent / "external", folder, replay)
    external.verify(old, versions)
    caps = list(external.pack_caps(home, grades))
    external.caps_report(old, caps)
    attempts = list(evidence.collect(home, allow_pending))
    score.paper(attempts)
    OUT.mkdir(exist_ok=True, parents=True)
    for name, rows in zip(TABLES, (attempts, old, versions, caps), strict=True):
        write(name, rows)
    save(OUT / "summary.json", summary(), replace=True)
    (OUT / "first.csv").write_text(timing_table(attempts))
    save(MANIFEST, manifest(), replace=True)
    return check()

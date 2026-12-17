"""Prompt export, exact regrade and public-only bridge."""

import hashlib
from collections import defaultdict
from pathlib import Path

from v4 import panel
from v4.panel import check, digest, read, save

from . import batches, lineage, timing

PROTOCOL = "dram-bench-public-0.5"
MODEL = "GPT-6.3 Astra Max (session, Python allowed)"
D = Path("data/v5")
R = Path("results/v5")
PACKS = {
    "timing": (["d03", "d10"], ["Q", "D"], timing),
    "chain-yield": (["d06", "d08", "d09"], ["Q", "D", "X"], lineage),
    "mix-shift": (["d06", "d09"], ["Q", "D"], lineage),
    "monitor": (["d03", "d10"], ["D", "E"], None),
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def assignment(dest=None):
    manifest = batches.freeze(dest)
    check(manifest == read(D / "pilot.json"), "prompt drift")
    if dest:
        p = Path(dest) / "DV"
        p.mkdir(exist_ok=False)
        (p / "monitor-task.md").write_bytes((D / "monitor-task.md").read_bytes())
    return digest(manifest)


def score(directory, model):
    check(type(model) == str and model.strip() == model and model, "model name")
    out = dict(
        model=model,
        protocol=PROTOCOL,
        assignment=assignment(),
        rank_eligible=False,
        eligible_for_benchmark_gold=False,
        production_authorized=False,
        jedec_coverage=None,
        submissions={},
        results={},
    )
    for prefix, m in [("T", timing), ("F", lineage)]:
        answers = {}
        for name, _, keys in batches.split():
            if not name.startswith(prefix):
                continue
            f = Path(directory) / (name + ".json")
            raw = read(f) if f.is_file() else {}
            check(
                type(raw) == dict and not raw.keys() - keys.keys(),
                "unassigned response",
            )
            out["submissions"][name] = dict(
                answer_sha256=sha(f) if f.is_file() else None,
                received=len(raw),
                expected=len(keys),
            )
            answers.update({keys[k]: v for k, v in raw.items()})
        result = m.score(answers)
        if m is lineage:
            meta = {c["id"]: c for c in lineage.cases()}
            result["items"] = [
                dict(id=k, cluster=meta[k]["cluster"], family=meta[k]["family"], **v)
                for k, v in result["items"].items()
            ]
        out["results"][prefix] = result
    return out


def overlay(target):
    from v3 import dpb

    p = Path(target).resolve()
    base = panel.overlay(p)
    from dramprobench.project_validation import validate_project_files

    manifest = p / "evalforge/suite-manifest.json"
    packs = p / "tasks/external/taskpacks.json"
    ef, groups = read(manifest), read(packs)
    catalog = []
    for name, (domains, caps, module) in PACKS.items():
        key = "dram-bench-v5-" + name
        cases = (
            [c for c in module.cases() if module is timing or c["family"] == name]
            if module
            else [
                dict(
                    id="window-monitor",
                    family="monitor",
                    cluster="monitor",
                    prompt=(D / "monitor-task.md").read_text(),
                )
            ]
        )
        for c in cases:
            catalog.append(
                dict(
                    id=c["id"],
                    source_family=c["family"],
                    cluster=c["cluster"],
                    prompt_sha256=hashlib.sha256(c["prompt"].encode()).hexdigest(),
                    taskpack=key,
                    split="public-dev",
                    eligible_for_benchmark_gold=False,
                )
            )
        groups["taskpacks"].append(
            dict(
                id=key,
                domains=domains,
                capabilities=caps,
                tools=["iverilog" if not module else "standard"],
                maturity="public-proxy",
                realism_caps={"public_tasks": "R2" if not module else "R1"},
                limitation="Synthetic contract only. No product conformance or production decision.",
                external_dependency=False,
                evidence={
                    "catalog": "external/diagnostics-v5.json",
                    "eligible_for_benchmark_gold": False,
                },
            )
        )
        ef["profiles"][key] = dict(
            provider=PROTOCOL,
            expected_cases=len(cases),
            leaderboard_eligible=False,
            taskpack=key,
            source=name,
        )
    check(
        len({c["id"] for c in catalog}) == len(catalog) == 142,
        "duplicate or omitted prompt",
    )
    dpb.save(manifest, ef)
    dpb.save(packs, groups)
    save(p / "external/diagnostics-v5.json", catalog)
    save(p / "external/reuse-v5.json", read(D / "external.json"))
    validation = validate_project_files(p)
    check(validation["valid"], validation["errors"])
    return dict(
        previous=base,
        added_v5_packs=len(PACKS),
        new_cases=len(catalog),
        validated=True,
        external_reviews=7,
        official_eligible=False,
    )


def evalforge(target, source, model):
    from v3 import bridge

    graded = score(source, model)
    cards = []
    for batch in graded["results"].values():
        check(not batch["missing"], "incomplete submissions")
        groups = defaultdict(dict)
        for x in batch["items"]:
            groups[x["family"]][x["id"]] = int(x["passed"])
        for name, values in sorted(groups.items()):
            cards.append(
                bridge._card(
                    model,
                    PROTOCOL,
                    name,
                    values,
                    graded["assignment"],
                    "v5-local-regrade",
                )
            )
    return bridge.evalforge(target, cards)

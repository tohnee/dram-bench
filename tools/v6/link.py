"""Export local source-bound evidence into v5 gate, DRAM-ProBench and EvalForge."""

from . import ddr
from v4.panel import read, save, digest
from pathlib import Path
import hashlib, json

R = ddr.R


def evidence(p):
    from v5 import compliance

    p = Path(p)
    p.mkdir(parents=True, exist_ok=False)

    def put(file, data):
        save(p / file, data)
        return dict(
            file=file, sha256=hashlib.sha256((p / file).read_bytes()).hexdigest()
        )

    data = read(R / "ddr.json")
    rows = data["rows"]
    cfgs = [
        dict(
            id=f"{s}B-x{w}",
            part="DDR5 vendor proxy",
            speed=str(s) + "B",
            organization="x" + str(w),
            density="16Gb",
            temperature="nominal",
            mode="1N BL16 normal REFab",
            voltage="nominal",
            clock=str(2000000 // s) + "ps",
            topology="single rank",
        )
        for s, w in ddr.PROFILES
    ]

    def cfg(x):
        return f"{x['speed']}B-x{x['width']}"

    plan = dict(
        type="synthetic",
        standard="vendor DDR5 diagnostic",
        revision="SK hynix rev 1.1 Aug 2023",
        errata_review="not assessed outside local probes",
        scope=data["scope"],
        rights_record="derived local tests only",
        inventory_owner="generator",
        reviewer="unfilled-review",
        adjudicator="unfilled-chair",
        source=put(
            "vectors.json", dict(reference=data["vendor_sha256"], cases=ddr.cases())
        ),
        requirements=[
            dict(
                id=x["rule"],
                locator="/".join(
                    sorted(
                        set(r["source_table"] for r in rows if r["rule"] == x["rule"])
                    )
                ),
                topic="command timing",
                obligation=x["rule"],
                method="minimum boundary first beat",
                kind="min",
            )
            for x in rows[:13]
        ],
        configs=cfgs,
        matrix=[
            dict(
                req=r["rule"],
                cfg=cfg(r),
                basis="table " + r["source_table"],
                applies=True,
                unit="CK",
                limit=r["first_beat_gap"],
                derivation=r["derivation"] + " plus command duration correction",
            )
            for r in rows
        ],
    )
    put("plan.json", plan)
    frozen = digest(plan)
    observations = []
    for r in rows:
        pair = dict(req=r["rule"], cfg=cfg(r))
        witnesses = []
        for origin, version in [
            ("ramulator", data["ramulator_revision"]),
            (
                "icarus",
                hashlib.sha256(
                    Path(__file__).with_name("history.sv").read_bytes()
                ).hexdigest(),
            ),
        ]:
            tag = r["id"] + "-" + origin
            w = dict(origin=origin, version=version, run_id=tag)
            raw = put(
                tag + ".raw.json",
                dict(
                    **w,
                    prefix=r["prefix"],
                    query=r["query"],
                    ticks=r["ticks"],
                    ready=r[origin],
                ),
            )
            points = {
                name: dict(
                    unit="CK", value=r["first_beat_gap"] + i - 1, accepted=r[origin][i]
                )
                for i, name in enumerate(["minus", "at", "plus"])
            }
            witnesses.append(
                dict(
                    **w,
                    **put(
                        tag + ".json",
                        dict(
                            **w,
                            **pair,
                            plan_sha256=frozen,
                            kind="min",
                            coverage_hit=True,
                            points=points,
                            raw=raw,
                        ),
                    ),
                )
            )
        observations.append(dict(**pair, witnesses=witnesses))
    put("observations.json", dict(plan_sha256=frozen, results=observations))
    result = compliance.review(p, frozen)
    result["individually_detected"] = sum(r["killed"] for r in rows)
    return result


def overlay(p):
    from v5 import study
    from v3 import dpb

    p = Path(p).resolve()
    base = study.overlay(p)
    from dramprobench.project_validation import validate_project_files

    manifest, packs = (
        p / "evalforge/suite-manifest.json",
        p / "tasks/external/taskpacks.json",
    )
    ef, groups = read(manifest), read(packs)
    catalog = []
    for name, count, domain, caps, tool in [
        ("ddr", 104, ["d03", "d10"], ["Q", "D"], "standard"),
        ("smartmem", 21, ["d09"], ["D"], "standard"),
        ("secom", 22, ["d06"], ["D"], "standard"),
        ("repair", 7, ["d03"], ["G", "E"], "standard"),
        ("monitor", 1, ["d03", "d10"], ["D", "E"], "iverilog"),
    ]:
        key = "dram-bench-v6-" + name
        ef["profiles"][key] = dict(
            provider="diagnostic-v6",
            expected_cases=count,
            leaderboard_eligible=False,
            taskpack=key,
            source=name,
        )
        groups["taskpacks"].append(
            dict(
                id=key,
                domains=domain,
                capabilities=caps,
                tools=[tool],
                maturity="public-proxy",
                realism_caps={"public_tasks": "R1"},
                limitation="Local research only, no signoff. SmartMem noncommercial only.",
                external_dependency=True,
                evidence=dict(
                    catalog="external/diagnostics-v6.json",
                    eligible_for_benchmark_gold=False,
                ),
            )
        )
        catalog.append(
            dict(
                taskpack=key,
                units=count,
                split="public-dev",
                eligible_for_benchmark_gold=False,
            )
        )
    dpb.save(manifest, ef)
    dpb.save(packs, groups)
    save(p / "external/diagnostics-v6.json", catalog)
    validation = validate_project_files(p)
    if not validation["valid"]:
        raise ValueError(validation["errors"])
    return dict(
        previous=base,
        validated=True,
        added_v6_packs=len(catalog),
        official_eligible=False,
    )


def database(p):
    from v3 import bridge

    raw = read(R / "paired.json")
    cards = []
    for name, rows in raw["rows"].items():
        for i, m in enumerate(raw["models"]):
            values = {
                str(j): int(scores[i][0] == 2) for j, (g, b, scores) in enumerate(rows)
            }
            cards.append(
                bridge._card(
                    m["model"],
                    "v6-order-robust",
                    name,
                    values,
                    digest(rows),
                    "v6-forced-ab",
                )
            )
    return bridge.evalforge(p, cards)


if __name__ == "__main__":
    import sys

    print(
        json.dumps(
            dict(evidence=evidence, dpb=overlay, ef=database)[sys.argv[1]](
                Path(sys.argv[2])
            ),
            indent=1,
        )
    )

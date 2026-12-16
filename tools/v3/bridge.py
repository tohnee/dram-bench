"""DRAM-ProBench source-family records and EvalForge SQLite import, offline."""

from pathlib import Path
import csv, json, sys, os, re, math
from v3.engine import ART, validate, digest, read
from v3.sources import ROOT, LOCK
from v3.native import unique


def card(model, protocol, suite, values, revision, source, metric="pass"):
    if not values or any(
        type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1
        for v in values.values()
    ):
        raise ValueError("no implicit scores for missing evidence")
    return dict(
        model=model,
        protocol=protocol,
        suite=suite,
        rewards=values,
        revision=revision,
        source=source,
        metric=metric,
    )


def engineering(replay):
    canonical = validate()
    ids = {(t["suite"], t["id"]) for t in canonical["items"]}
    if (
        replay["protocol"] != canonical["protocol"]
        or replay["dataset"] != canonical["dataset"]
        or len(replay["items"]) != len(ids)
        or {(t["suite"], t["id"]) for t in replay["items"]} != ids
    ):
        raise ValueError("non-matching engineering task set")
    if any(type(x[f]) != bool for x in replay["items"] for f in ("passed", "first")):
        raise ValueError("not boolean")
    model = replay["model"] + " / " + replay["effort"]
    for s in canonical["suites"]:
        group = s["suite"]
        for phase in ("first", "passed") if group == "debug" else ("passed",):
            values = {
                t["id"]: int(t[phase]) for t in replay["items"] if t["suite"] == group
            }
            yield card(
                model,
                replay["protocol"],
                group + ("_first" if phase == "first" else ""),
                values,
                replay["dataset"],
                replay["source"],
            )


def origin_cards():
    replay = validate()
    yield from engineering(replay)
    dpb = read("results/v2/dram72.json")
    catalog = unique(
        [json.loads(x) for x in Path("data/dram72.jsonl").read_text().splitlines()],
        "id",
    )
    if unique(dpb["items"], "id").keys() != catalog.keys() or len(catalog) != 72:
        raise ValueError("wrong dev split")
    yield card(
        "gpt-6.3-astra / max",
        dpb["meta"]["protocol"],
        "dram72",
        {i["id"]: int(i["state"] == "pass") for i in dpb["items"]},
        dpb["meta"]["dataset_hash"],
        "public-dev 0.2.2",
    )
    with (ART / "matrix.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    if {t["id"] for t in read("data/v3/index.json")["siliconbench"]} != unique(
        rows, "task"
    ).keys():
        raise ValueError("board mismatch")
    for key in list(rows[0])[4:]:
        yield card(
            key + " / high",
            "upstream-high",
            "siliconbench",
            {x["task"]: int(x[key]) for x in rows},
            LOCK["groups"]["board"]["revision"],
            "public-board",
        )


def crosswalk():
    """Preserve only native DPB tags. Additional items are diagnostic extensions."""
    rows = [
        dict(
            id=x["id"],
            family=x["family"],
            capability=x["capability"],
            domain=x["group"],
            suite="dram72",
            split="public-dev",
            eligible_for_benchmark_gold=False,
        )
        for x in map(json.loads, Path("data/dram72.jsonl").read_text().splitlines())
    ]
    kinds = dict(petri="Q", debug="D", fab="X", eco="E", swe="E", repo="E", silicon="D")
    for x in validate()["items"]:
        rows.append(
            dict(
                id=x["id"],
                family=x["cluster"],
                suite=x["suite"],
                capability=kinds[x["suite"]],
                domain="extension",
                split="public-diagnostic",
                eligible_for_benchmark_gold=False,
            )
        )
    for key, records in read("data/v3/index.json").items():
        for x in records:
            rows.append(
                dict(
                    id=x["id"],
                    suite=key,
                    family=x.get("repo") or x.get("pdk") or x["id"],
                    domain="upstream",
                    split="external",
                    capability=None,
                    eligible_for_benchmark_gold=False,
                )
            )
    return rows


def imported(normalized, model, protocol):
    if (
        normalized["observed"] != normalized["total"]
        or normalized["mean_fraction"] is None
    ):
        raise ValueError("incomplete external evidence, keep outside the board")
    return card(
        model,
        protocol,
        normalized["suite"],
        normalized["rewards"],
        normalized["revision"],
        normalized["evidence"],
        normalized["metric"],
    )


def sealed(file):
    """Local-only input after signoff. Keep all private questions outside git."""
    obj = read(file)
    if set(obj) != {
        "model",
        "protocol",
        "suite",
        "revision",
        "rows",
    } or not re.fullmatch(r"[a-f0-9]{64}", obj["revision"]):
        raise ValueError("invalid private manifest")
    rows = unique(obj["rows"], "id")
    values = {}
    for k, v in rows.items():
        if (
            set(v) != {"id", "source_family", "judge", "passed", "evidence_sha256"}
            or v["judge"]
            not in ["measurement", "simulation", "unit-tests", "expert-adjudication"]
            or type(v["passed"]) != bool
            or not all(
                re.fullmatch("[0-9a-f]{64}", v[field])
                for field in ("id", "source_family", "evidence_sha256")
            )
        ):
            raise ValueError("sealed evidence contract")
        values[k] = int(v["passed"])
    return card(
        obj["model"],
        "sealed/" + obj["protocol"],
        obj["suite"],
        values,
        obj["revision"],
        "local-only",
    )


def evalforge(target, cards, backend=None):
    """Exactly one benchmark per SuiteRun. The DB is new, with all providers disabled."""
    target = Path(target).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(target)
    groups = {}
    seen = set()
    for c in cards:
        key = (c["protocol"], c["suite"], c["revision"], c["metric"])
        if (key, c["model"]) in seen:
            raise ValueError("duplicate model in cell")
        seen.add((key, c["model"]))
        if key in groups and groups[key][0]["rewards"].keys() != c["rewards"].keys():
            raise ValueError("different samples")
        groups.setdefault(key, []).append(c)
    if not groups:
        raise ValueError("no results")
    sys.path.insert(0, str(Path(backend or ROOT / "ef/backend").resolve()))
    os.environ["EVAL_DATABASE_URL"] = "sqlite:///" + str(target)
    from app.db import Base
    from app.models import ProviderConfig, SuiteRun, Attempt
    from app.services.scoring import leaderboard
    from sqlalchemy.orm import Session
    from sqlalchemy import create_engine, URL

    engine = create_engine(URL.create("sqlite", database=str(target)))
    Base.metadata.create_all(engine)
    target.chmod(0o600)
    providers = {}
    audits = []
    with Session(engine) as s:
        for (protocol, suite, revision, metric), members in groups.items():
            ids = sorted(members[0]["rewards"])
            catalog = dict(id=suite, name=suite, category="diagnostic", weight=1)
            snap = dict(
                profile=dict(
                    id="dram_v3",
                    protocol=protocol,
                    index_name=suite + " only",
                    benchmarks=[catalog],
                ),
                benchmarks=[catalog],
                task_ids=ids,
                metric=metric,
                revision=revision,
                usage="unknown; default DB zero is not a measurement",
            )
            run = SuiteRun(
                name=suite + " · " + protocol,
                profile_id="dram_v3",
                status="completed",
                dry_run=False,
                config_snapshot_json=json.dumps(snap),
            )
            s.add(run)
            s.flush()
            for c in members:
                label = c["model"]
                if label not in providers:
                    prov = ProviderConfig(
                        display_name=label,
                        model_id=label,
                        api_base="http://127.0.0.1:1",
                        slot="import-" + digest(label)[:16],
                        enabled=False,
                        reasoning_effort="unspecified",
                    )
                    s.add(prov)
                    s.flush()
                    providers[label] = prov
                values = [c["rewards"][i] for i in ids]
                s.add(
                    Attempt(
                        suite_run_id=run.id,
                        provider_config_id=providers[label].id,
                        benchmark_id=suite,
                        benchmark_name=suite,
                        harness=protocol,
                        seed=0,
                        task_count=len(ids),
                        status="completed",
                        score=sum(values) / len(ids),
                        solved=sum(x == 1 for x in values),
                        total=len(ids),
                        reward_vector_json=json.dumps(values),
                        dataset_revision=revision,
                        runner_version="v0.3 replay",
                        command_json=json.dumps(["import", c["source"]]),
                    )
                )
            s.flush()
            output = leaderboard(s, run.id)
            scores = {
                r["model"]: r["benchmarks"][suite]["score"] for r in output["rows"]
            }
            expected = {
                c["model"]: round(100 * (sum(c["rewards"].values()) / len(ids)), 2)
                for c in members
            }
            if expected != scores:
                raise RuntimeError("EvalForge score drift")
            audits.append(
                dict(
                    protocol=protocol,
                    suite=suite,
                    metric=metric,
                    n=len(ids),
                    scores=scores,
                )
            )
        s.commit()
    engine.dispose()
    return dict(
        backend_revision=LOCK["git"]["ef"]["revision"] if not backend else "custom",
        runs=len(audits),
        providers=len(providers),
        checks=audits,
    )

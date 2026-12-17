"""DRAM-ProBench source-family records and EvalForge SQLite import, offline."""

from pathlib import Path
import csv, json, sys, os, re, math
from v3.engine import ART, validate, validate_report, digest, read
from v3.sources import ROOT, LOCK
from v3.native import unique, external_schema


def _card(model, protocol, suite, values, revision, source, metric="pass"):
    labels = (model, protocol, suite, revision, source, metric)
    if any(type(s) != str or not s.strip() or s != s.strip() for s in labels):
        raise ValueError("invalid score label")
    if type(values) != dict or any(type(k) != str or not k for k in values):
        raise ValueError("missing task labels")
    if not values or any(
        type(v) not in (int, float)
        or not 0 <= v <= 1
        or (metric == "pass" and v not in (0, 1))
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


def card(model, protocol, suite, rewards, revision, source, metric="pass"):
    """Read an external --cards file. Validate the cohort even without normalize.

    This is a structural check. A score vector cannot attest model identity or
    replace independent review of the upstream run and its per-seed artifacts.
    """
    row = _card(model, protocol, suite, rewards, revision, source, metric)
    if (
        source != "external-import"
        or protocol.startswith("sealed/")
        or protocol in ("upstream-high", "dram-engineering-0.3")
    ):
        raise ValueError("reserved source or protocol")
    ids, version, measure = external_schema(suite)
    if rewards.keys() != ids or revision != version or metric != measure:
        raise ValueError("external task IDs, revision or metric mismatch")
    return row


def engineering(replay):
    validate_report(replay)
    model = replay["model"] + " / " + replay["effort"]
    for s in replay["suites"]:
        group = s["suite"]
        for phase in ("first", "passed") if group == "debug" else ("passed",):
            values = {
                t["id"]: int(t[phase]) for t in replay["items"] if t["suite"] == group
            }
            yield _card(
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
    yield _card(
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
        yield _card(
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
    row = card(
        model,
        protocol,
        normalized["suite"],
        normalized["rewards"],
        normalized["revision"],
        normalized["evidence"],
        normalized["metric"],
    )
    n = len(row["rewards"])
    mean = normalized.get("mean_fraction")
    if (
        any(
            type(normalized.get(k)) != int or normalized[k] != n
            for k in ("observed", "total")
        )
        or normalized.get("incomplete") != {}
        or type(mean) not in (float, int)
        or not 0 <= mean <= 1
        or not math.isclose(
            mean, math.fsum(row["rewards"].values()) / n, rel_tol=0, abs_tol=1e-12
        )
    ):
        raise ValueError("inconsistent or incomplete external evidence")
    return row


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
    return _card(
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

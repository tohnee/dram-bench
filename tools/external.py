"""Pinned public SWE data, scripts, model cards and SkyWater primitives."""

import argparse
import collections
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from assets import fetch, valid
from export import root

FILES = json.loads((root / "data/v2/sources.json").read_text())
BASE = Path(os.environ.get("BENCH_VAULT", root / "vault/v2"))


def prepare(vault, action):
    for rec in FILES:
        dest = vault / rec["path"]
        if valid(dest, rec):
            continue
        if action != "fetch":
            raise ValueError(f"missing or changed: {dest}")
        fetch(dest, rec)
    return dict(files=len(FILES), bytes=sum(t["size"] for t in FILES))


def parquet(vault, origin, split=None, columns=None):
    import pyarrow.parquet as pq

    for rec in FILES:
        path = rec["path"]
        if rec["key"] != origin or not path.endswith(".parquet"):
            continue
        name = Path(path).name.split("-")[0]
        if split is not None and name != split:
            continue
        if not valid(vault / path, rec):
            raise ValueError("bad parquet " + path)
        for batch in pq.ParquetFile(vault / path).iter_batches(
            batch_size=32, columns=columns
        ):
            for row in batch.to_pylist():
                yield name, row


def inventory(vault):
    result = prepare(vault, "verify")
    allids = {}
    for key in ("benchlive", "rebro"):
        rows = collections.Counter()
        ids = collections.defaultdict(collections.Counter)
        repos = collections.defaultdict(set)
        for name, row in parquet(vault, key, columns=["instance_id", "repo"]):
            rows[name] += 1
            ids[name][row["instance_id"]] += 1
            repos[name].add(row["repo"])
        allids[key] = set().union(*ids.values())
        result[key] = dict(
            all_distinct=len(allids[key]),
            splits={
                s: dict(
                    rows=n,
                    distinct=len(ids[s]),
                    repos=len(repos[s]),
                    duplicates=sorted(k for k, v in ids[s].items() if v > 1),
                )
                for s, n in rows.items()
            },
        )
    result["common_instance_ids"] = sorted(allids["benchlive"] & allids["rebro"])
    return result


def extract(vault, key, dest):
    rec = next(r for r in FILES if r["path"] == "scripts/" + key + ".tar.gz")
    if not valid(vault / rec["path"], rec):
        raise ValueError("bad harness " + key)
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        with tarfile.open(vault / rec["path"]) as z:
            if z.pax_headers.get("comment") != rec["revision"]:
                raise ValueError("wrong revision")
            z.extractall(d, filter="data")
        (src,) = Path(d).iterdir()
        if dest.exists():
            dest.rmdir()
        src.rename(dest)


def stage(vault, key, split, ids, out, predictions=None):
    # Freeze the denominator before publishing the prompt list. Gold never enters the agent view.
    if len(set(ids)) != len(ids) or not ids:
        raise ValueError("select distinct IDs")
    cases = {}
    for name, task in parquet(vault, key, split):
        i = task["instance_id"]
        if i not in ids:
            continue
        if i in cases:
            raise ValueError("ambiguous duplicated ID " + i)
        cases[i] = task
    if set(cases) != set(ids):
        raise ValueError("unknown IDs for this split")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    hidden = out / "grader"
    hidden.mkdir(mode=0o700)
    (out / "prompts.jsonl").write_text(
        "".join(
            json.dumps(dict(id=i, prompt=cases[i]["problem_statement"])) + "\n"
            for i in ids
        )
    )
    (out / "ids.json").write_text(json.dumps(ids))
    dataset = hidden / "dataset.jsonl"
    dataset.write_text("".join(json.dumps(cases[i], default=str) + "\n" for i in ids))
    runner = hidden / "runner"
    extract(vault, key, runner)
    if key == "benchlive":
        extract(vault, "repolaunch", runner / "launch")
    pred = "gold"
    if predictions:
        data = [json.loads(s) for s in predictions.read_text().splitlines()]
        obj = {
            r["id"]: dict(
                instance_id=r["id"],
                model_name_or_path="candidate",
                model_patch=r["output"],
            )
            for r in data
        }
        if len(obj) != len(data) or set(obj) != set(ids):
            raise ValueError("prediction IDs must match")
        f = hidden / "pred.json"
        f.write_text(json.dumps(obj))
        pred = str(f)
    if key == "benchlive":
        cmd = [
            "python",
            "-m",
            "evaluation.evaluation",
            "--dataset",
            str(dataset),
            "--platform",
            "linux",
            "--patch_dir",
            pred,
            "--output_dir",
            str(hidden / "logs"),
            "--workers",
            "1",
            "--instance_ids",
            *ids,
        ]
    else:
        cmd = [
            "python",
            "-m",
            "swebench.harness.run_evaluation",
            "--dataset_name",
            str(dataset),
            "--predictions_path",
            pred,
            "--cache_level",
            "instance",
            "--max_workers",
            "1",
            "--namespace",
            "swerebench",
            "--run_id",
            "frozen",
            "--instance_ids",
            *ids,
        ]
    plan = dict(
        suite=key,
        split=split,
        mode="candidate" if predictions else "reference",
        cwd=str(runner),
        install=["python", "-m", "pip", "install", "-e", "."]
        + (["./launch"] if key == "benchlive" else []),
        cmd=cmd,
    )
    (hidden / "plan.json").write_text(json.dumps(plan, indent=1))
    return plan


def normalize(ids, results):
    if len(ids) != len(set(ids)) or not ids:
        raise ValueError("need distinct IDs")
    byid = {}
    for i, val in results:
        if i not in ids or i in byid:
            raise ValueError("duplicate or unknown ID " + str(i))
        byid[i] = val
    states = {i: byid.get(i, "missing") for i in ids}
    return dict(
        n=len(ids),
        passed=sum(v == "pass" for v in states.values()),
        items=states,
        missing=sum(v == "missing" for v in states.values()),
    )


def harvest(ids, directory, kind):
    rows = []
    if kind == "harbor":
        for f in directory.rglob("result.json"):
            r = json.loads(f.read_text())
            if "task_name" not in r:
                continue
            task = r["task_name"]
            scores = (r.get("verifier_result") or {}).get("rewards") or {}
            val = scores.get("reward")
            outcome = (
                "error"
                if r.get("exception_info") or val is None
                else "pass"
                if val == 1
                else "fail"
                if val == 0
                else "nonbinary"
            )
            rows.append((task, outcome))
    else:
        for f in directory.rglob("report.json"):
            r = json.loads(f.read_text())
            pairs = (
                [(r.get("instance_id", f.parent.name), r)]
                if "resolved" in r
                else r.items()
            )
            for i, t in pairs:
                if not isinstance(t, dict) or "resolved" not in t:
                    continue
                rows.append(
                    (
                        i,
                        "pass"
                        if t["resolved"] is True
                        else "fail"
                        if t["resolved"] is False
                        else "error",
                    )
                )
    return normalize(ids, rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["fetch", "verify", "index", "stage", "collect"])
    p.add_argument("--vault", type=Path, default=BASE)
    p.add_argument("--suite", choices=["benchlive", "rebro", "harbor"])
    p.add_argument("--split")
    p.add_argument("--id", action="append")
    p.add_argument("--dir", type=Path)
    p.add_argument("--predictions", type=Path)
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    if a.action in ["fetch", "verify"]:
        result = prepare(a.vault, a.action)
    elif a.action == "index":
        result = inventory(a.vault)
    else:
        if not a.dir or not a.id or not a.suite:
            p.error("supply --dir, --suite and --id")
        if a.action == "collect":
            result = harvest(a.id, a.dir, a.suite)
        else:
            if a.suite == "harbor":
                p.error("use harbor_run.py for launch")
            result = stage(
                a.vault,
                a.suite,
                a.split or ("full" if a.suite == "benchlive" else "test"),
                a.id,
                a.dir,
                a.predictions,
            )
            if a.execute:
                if not shutil.which("docker"):
                    p.error(
                        "requires separate Docker host and installed upstream environment"
                    )
                subprocess.run(
                    ["docker", "info"], check=True, stdout=subprocess.DEVNULL
                )
                subprocess.run(result["cmd"], cwd=result["cwd"], check=True)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()

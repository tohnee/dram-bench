"""Pin public inputs. No automatic installation or model requests."""

import concurrent.futures as cf
import hashlib, json, subprocess, tarfile, tempfile
from pathlib import Path
from urllib.parse import quote
from assets import valid, fetch, sha

ROOT = Path("vault/v3")
LOCK = json.loads(Path("data/v3/lock.json").read_text())


def records(scope):
    for k, r in LOCK["git"].items():
        if scope in ("trial", "all", "runtime") or (scope == "catalog" and k != "pdk"):
            yield r
    if scope != "catalog":
        for s in json.loads(Path("data/v3/swe.json").read_text()):
            yield s["archive"]
    for k, g in LOCK["groups"].items():
        if scope == "trial" and k != "board":
            continue
        for f, (size, h) in g["files"].items():
            if "runtimes.tar" in f and scope != "runtime":
                continue
            if "environments.tar" in f and scope == "catalog":
                continue
            yield dict(
                path=k + "/" + f,
                sha256=h,
                size=size,
                url=g["url"] + quote(f, safe="/-_.~"),
            )


def safe_extract(path, folder, rev):
    if folder.exists():
        # Never overlay a possibly changed checkout with a second archive.
        with tarfile.open(path) as t:
            for entry in t:
                if entry.isfile():
                    member = folder / entry.name.partition("/")[2]
                    if (
                        member.is_symlink()
                        or not member.is_file()
                        or member.stat().st_size != entry.size
                        or hashlib.file_digest(
                            t.extractfile(entry), "sha256"
                        ).hexdigest()
                        != sha(member)
                    ):
                        raise ValueError("Changed upstream source: " + str(member))
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        with tarfile.open(path) as t:
            if t.pax_headers.get("comment") != rev:
                raise ValueError("commit mismatch")
            t.extractall(temp, filter="data")
        (src,) = Path(temp).iterdir()
        src.rename(folder)


def metadata(folder):
    """Select tasks, tool descriptions and rubrics only. No runtime is executed."""
    archive = folder / "archives/environments.tar.zst.part-000"
    subprocess.run(
        [
            "tar",
            "--zstd",
            "-xf",
            str(archive.resolve()),
            "--wildcards",
            "--no-same-owner",
            "environments/*/tasks.json",
            "environments/*/intermediate/step_5_bundle.json",
            "rubrics/*/verifier/*",
        ],
        cwd=folder,
        check=True,
    )


def prepare(scope="trial", download=False):
    if scope not in {"trial", "catalog", "all", "runtime"}:
        raise ValueError(scope)
    recs = list(records(scope))

    def ensure(r):
        path = ROOT / r["path"]
        if not valid(path, r):
            if not download:
                raise ValueError("Missing or changed " + r["path"])
            fetch(path, r)

    with cf.ThreadPoolExecutor(6) as pool:
        list(pool.map(ensure, [r for r in recs if r["size"] < 1 << 30]))
    for r in recs:
        if r["size"] >= 1 << 30:
            ensure(r)
    for k, g in LOCK["git"].items():
        if g in recs:
            safe_extract(ROOT / g["path"], ROOT / k, g["revision"])
    if scope in {"all", "runtime"} and download:
        metadata(ROOT / "midata")
    return dict(scope=scope, files=len(recs), bytes=sum(x["size"] for x in recs))


def native_index():
    """Use both upstream loaders, check netlists and allowed edit paths, emit IDs only."""
    import pyarrow.parquet as pq
    import sys, tomllib

    sys.path[:0] = [str((ROOT / k).resolve()) for k in ("ic", "mi")]
    from benchmarking.tasks.contract import load_task
    from micius_eval.semiconductor_agent.data import load_cases

    rows = pq.read_table(ROOT / "icdata/data.parquet").to_pylist()
    iq = []
    for r in rows:
        for key in ("case", "pdk", "netlist"):
            f = ROOT / "icdata" / r[key + "_path"]
            if sha(f) != r[key + "_sha256"]:
                raise ValueError(f)
        t = load_task((ROOT / "icdata" / r["case_path"]).resolve())
        if t.description()["id"] != r["id"]:
            raise ValueError(r["id"])
        iq.append(
            dict(
                id=r["id"],
                pdk=r["pdk"],
                core=r["in_core"],
                task_sha256=t.digest,
                case=r["case_path"],
            )
        )
    mi = []
    for case in load_cases(ROOT / "midata"):
        if not case.rubric_dir or not case.task.get("task_text"):
            raise ValueError(case.case_id)
        rubric = case.rubric_dir / "rubrics.json"
        if not json.loads(rubric.read_text()):
            raise ValueError(case.case_id)
        mi.append(
            dict(
                id=case.case_id,
                task_id=case.task["task_id"],
                rubric_sha256=sha(rubric),
                prompt_sha256=hashlib.sha256(
                    case.task["task_text"].encode()
                ).hexdigest(),
            )
        )
    si = []
    for task in sorted((ROOT / "si/tasks").glob("*/task.toml")):
        cfg = tomllib.loads(task.read_text())
        parent = task.parent
        for f in ["instruction.md", "tests/test.sh", "solution/solve.sh"] + [
            "environment/public/" + p for p in cfg["siliconbench"]["allowed_edits"]
        ]:
            if not (parent / f).is_file():
                raise ValueError(parent / f)
        m = cfg["metadata"]
        si.append(
            dict(
                id=m["task_id"],
                repo=m["repository"],
                stage=m["eda_stage"],
                seeds=cfg["siliconbench"]["grading_seeds"],
                prompt_sha256=sha(parent / "instruction.md"),
            )
        )
    for records, n in [(si, 94), (mi, 197), (iq, 92)]:
        if len(records) != n or len({r["id"] for r in records}) != n:
            raise ValueError(n)
    board = json.loads((ROOT / "board/tasks.json").read_text())
    if {r["id"]: r["repo"] for r in board} != {r["id"]: r["repo"] for r in si}:
        raise ValueError("task/board mismatch")
    if sum(x["core"] for x in iq) != 21 or len(set(x["pdk"] for x in iq)) != 4:
        raise ValueError("wrong IC core")
    return {"siliconbench": si, "iclayout": iq, "semiconductor_agent": mi}

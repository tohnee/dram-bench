"""Resolve local copies from existing upstream locks. No network except fetch()."""

import json
import os
import shutil
import sys
import tarfile
import tempfile
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from assets import normalized
from v5 import cvdp as cv
from v5 import dram_native as dram
from v5 import silicon as si

ROOT = Path(__file__).resolve().parents[2]
V = ROOT / "vault/v20"
DATA = ROOT / "data/v20"
OUT = ROOT / "results/v20"
WORK = ROOT / "runs/v20"
SI = ROOT / "vault/v3/si"
HEAVY = cv.NV / "cvdp_v1.1.0_agentic_heavy_code_generation_public"
SPLITS = {
    "cvdp": (cv.NON, cv.AGENT, cv.QA),
    "verified": (cv.NON, cv.AGENT, cv.HEAVY),
    "extension": (cv.HEAVY, *cv.COMMERCIAL),
}
TOTALS = {"silicon": 94, "cvdp": 517, "verified": 653, "extension": 355}
MODELS = ("gpt-6.3-astra", "deepseek-v4.1-flash", "kimi-k3.1-pro")


def need(ok, msg="bad or incomplete record"):
    if not ok:
        raise ValueError(msg)


def unique(pairs):
    d = {}
    for k, v in pairs:
        need(k not in d, "duplicate key " + k)
        d[k] = v
    return d


def load(path):
    return json.loads(
        Path(path).read_text(),
        object_pairs_hook=unique,
        parse_constant=lambda s: need(False, s),
    )


def digest(b):
    return sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def seal(x):
    return digest(
        json.dumps(
            x,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
    )


def save(p, x, replace=False):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w" if replace else "x") as f:
        json.dump(x, f, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def unpack(archive, dest):
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as t, tarfile.open(archive) as z:
        z.extractall(t, filter="data")
        (base,) = Path(t).iterdir()
        base.rename(dest)


def verify_tree(archive, dest):
    expected = set()
    with tarfile.open(archive) as z:
        for f in z:
            if not f.isfile():
                continue
            p = dest / f.name.partition("/")[2]
            need(
                p.is_file()
                and not p.is_symlink()
                and cv.sha(p) == sha256(z.extractfile(f).read()).hexdigest(),
                str(p),
            )
            expected.add(p)
    need(
        not dest.is_symlink()
        and all(
            not p.is_symlink()
            and (
                p.is_dir()
                or p in expected
                or (p.suffix == ".pyc" and p.parent.name == "__pycache__")
            )
            for p in dest.rglob("*")
        ),
        "source drift",
    )


def fetch():
    import subprocess

    from assets import atomic

    item = load(ROOT / "data/v3/lock.json")["git"]["si"]
    tar = SI.parent / "si.tgz"
    tar.parent.mkdir(exist_ok=True, parents=True)
    if not tar.exists():
        atomic(
            tar,
            item,
            lambda p: subprocess.run(
                [
                    "curl",
                    "-q",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "-fsSL",
                    "--retry",
                    "3",
                    item["url"],
                ],
                stdout=p,
                check=True,
            ),
        )
    need(normalized(tar) == item["tree"], "silicon tree")
    unpack(tar, SI)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(cv.fetch_one, cv.assets()))
    c = load(DATA / "chip-lock.json")
    cv.fetch_one((V / "cb.tgz", c["url"], c["size"], c["sha256"]))
    unpack(V / "cb.tgz", V / "cb")
    unpack(cv.BASE / "benchmark.tar.gz", V / "nv")
    unpack(dram.check_archive(load(dram.LOCK)), V / "dram")


def preflight():
    need(Path.cwd().resolve() == ROOT, "use repository root")
    sys.dont_write_bytecode = True
    cv.verify(list(cv.assets()))
    from .chip import analyzer

    analyzer()
    verify_tree(cv.BASE / "benchmark.tar.gz", V / "nv")
    verify_tree(dram.check_archive(load(dram.LOCK)), V / "dram")
    si.catalog()
    return cv.audit()


@lru_cache(maxsize=1)
def nv():
    sys.dont_write_bytecode = True
    os.environ["CVDP_HEAVY_REPOS_PATH"] = str(HEAVY)
    sys.path[:0] = [str(V / "nv"), str(V / "deps")]
    from src import preparation, subjective
    from src.adapters.harbor import cvdp

    return cvdp, preparation, subjective


def split_path(group, n):
    name = f"cvdp_v1.1.0_{n}.jsonl"
    if group == "verified":
        (path,) = cv.CA.glob("*/" + name)
        return path
    return cv.NV / name


def cards():
    """Yield source objects only on the evaluator side. No reference in the prompt."""
    for t in sorted((SI / "tasks").glob("*/task.toml")):
        cfg = tomllib.loads(t.read_text())
        yield (
            "silicon/" + t.parent.name,
            ("silicon", cfg["metadata"]["eda_stage"], t.parent),
        )
    for g, ns in SPLITS.items():
        for n in ns:
            for k, x in cv.read_split(split_path(g, n), cv.SPLITS[n]).items():
                yield (
                    g + "/" + k,
                    (
                        "qa"
                        if n == cv.QA
                        else "commercial"
                        if n in cv.COMMERCIAL
                        else "heavy"
                        if n == cv.HEAVY
                        else "code",
                        n,
                        x,
                    ),
                )
    for p in sorted((cv.CA / "ChipBench-verified").rglob("*_prompt.txt")):
        name = p.name.removesuffix("_prompt.txt")
        yield (
            "verified/chipbench/"
            + ("" if p.parent.parent.name == "Verilog Gen" else p.parent.name + "/")
            + name,
            ("chipbench", p.parent.name, p),
        )
    for p in sorted((cv.CA / "RTLLM-verified").rglob("design_description.txt")):
        yield "verified/rtllm/" + p.parent.name, ("rtllm", p.parent.parent.name, p)


def bank():
    rows = list(cards())
    d = dict(rows)
    need(
        len(rows) == len(d) and Counter(k.split("/")[0] for k in d) == TOTALS,
        "source count/IDs",
    )
    return d


def targets(card):
    # Agentic patch metadata is private to the grader.
    kind, _, x = card
    if kind in ("code", "heavy", "commercial"):
        return sorted(x.get("patch", x.get("output", {}).get("context", {})))
    return public(card)["paths"]


def public(card):
    kind, _, x = card
    if kind == "silicon":
        q = tomllib.loads((x / "task.toml").read_text())["siliconbench"]
        return {
            "prompt": (x / "instruction.md").read_text(),
            "paths": q["allowed_edits"],
            "public_tree": "workspace",
        }
    if kind in ("chipbench", "rtllm"):
        return {"prompt": x.read_text(), "paths": ["candidate.sv"]}
    src = x.get("input", x)
    msg = {"prompt": src["prompt"], "context": src.get("context", {})}
    if "system_message" in x:
        msg["system_message"] = x["system_message"]
    if kind != "qa" and "input" in x:
        msg["paths"] = targets(card)
    return msg


def export(card, dest):
    kind, _, x = card
    need(not dest.exists(), "export must be new")
    dest.mkdir(parents=True, mode=0o700)
    m = public(card)
    if kind == "silicon":
        shutil.copytree(x / "environment/public", dest / "workspace")
    elif kind == "heavy":
        nv()
        from src.adapters.harbor.heavy import materialize_repository, plan_repository

        plan = plan_repository(x["context"])
        materialize_repository(plan, dest / "workspace")
        m["public_tree"] = "workspace"
    save(dest / "prompt.json", m)


def inventory():
    h, prep, _ = nv()
    rows = []
    for key, card in bank().items():
        kind, part, x = card
        raw = public(card)
        r = {"id": key, "kind": kind, "split": part, "input_hash": seal(raw)}
        if isinstance(x, dict):
            r.update(
                category=x["categories"][0], record=seal(x), harness=seal(x["harness"])
            )
            prep.validate_datapoint_files(x)
            if kind in ("heavy", "code"):
                try:
                    h.validate_task_metadata(x)
                    plan = h.extract_verifier_plan(
                        h._files(x["harness"], harness=True), heavy=kind == "heavy"
                    )
                    r["plan"] = seal(plan)
                except ValueError as exc:
                    r["unsupported"] = type(exc).__name__
            if kind == "heavy":
                r["repo"] = x["context"]["repo"]
                r["revision"] = x["context"]["commit"]
        elif kind == "silicon":
            cfg = tomllib.loads((x / "task.toml").read_text())
            r.update(
                repo=cfg["metadata"]["repository"],
                seeds=cfg["siliconbench"]["grading_seeds"],
                harness=cv.sha(x / "tests/test.sh"),
            )
        else:
            r["harness"] = cv.sha(
                x.with_name(x.name.replace("_prompt.txt", "_test.sv"))
                if kind == "chipbench"
                else x.parent / "testbench.v"
            )
        rows.append(r)
    return rows

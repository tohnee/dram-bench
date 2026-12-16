"""Opt-in local diagnostics on locked v1 sources. These are not upstream leaderboard scores."""

import argparse
import base64
import collections
import functools
import hashlib
import itertools
import json
import pickletools
import re
import subprocess
import zlib
from pathlib import Path

import box
from assets import LOCK, valid
from export import root
from external import normalize

SOURCES = {
    "long": "hf/long/data.json",
    "repo": "hf/repo/data/test-00000-of-00001.parquet",
    "bird": "hf/bird/data/mini_dev_sqlite.jsonl",
    "big": "hf/big/data/v0.1.4-00000-of-00001.parquet",
    "bighard": "hf/bighard/data/v0.1.4-00000-of-00001.parquet",
}
for j in range(1, 7):
    SOURCES["lcb" + str(j)] = "hf/lcb/test" + (str(j) if j != 1 else "") + ".jsonl"


def locked(vault, key):
    rec = next(f for x in LOCK for f in x["files"] if f["path"] == key)
    if not valid(vault / key, rec):
        raise ValueError("missing or changed asset " + key)
    return vault / key


def records(suite, vault):
    f = locked(vault, SOURCES[suite])
    if suite == "long":
        with f.open() as src:
            chunk = []
            for line in src:
                if line.strip() in ["[", "]"]:
                    continue
                chunk.append(line)
                if line.startswith("  }"):
                    yield json.loads("".join(chunk).strip().rstrip(","))
                    chunk = []
            if chunk:
                raise ValueError("unexpected JSON array formatting")
    elif f.suffix == ".jsonl":
        with f.open() as src:
            for line in src:
                yield json.loads(line)
    else:
        import pyarrow.parquet as pq

        for batch in pq.ParquetFile(f).iter_batches(batch_size=16):
            yield from batch.to_pylist()


def literal(blob):
    # Only recognize a serialized single string. Never unpickle source material.
    if blob.lstrip().startswith("["):
        return json.loads(blob)
    dec = zlib.decompressobj()
    raw = dec.decompress(base64.b64decode(blob, validate=True), 256 << 20)
    if not dec.eof or dec.unused_data:
        raise ValueError("unexpected test size")
    values = []
    for op, arg, _ in pickletools.genops(raw):
        if op.name in ("BINUNICODE", "SHORT_BINUNICODE", "BINUNICODE8"):
            values.append(arg)
        elif op.name not in (
            "PROTO",
            "FRAME",
            "MEMOIZE",
            "STOP",
            "BINPUT",
            "LONG_BINPUT",
        ):
            raise ValueError("non-literal pickle")
    (text,) = values
    return json.loads(text)


@functools.cache
def schemas(vault):
    return json.loads(
        locked(vault, "hf/bird/baseline_inference/schemas/sqlite.json").read_text()
    )


def row(suite, x, vault):
    if suite == "long":
        return x["_id"], x["context"] + "\n" + x["question"] + "\n" + "\n".join(
            k + ". " + x["choice_" + k] for k in "ABCD"
        ) + "\nReturn only the letter."
    if suite == "repo":
        ctx = "\n".join("// " + g["path"] + "\n" + g["snippet"] for g in x["context"])
        return str(
            x["__index_level_0__"]
        ), "Return only the next RTL line.\n" + ctx + "\n// " + x[
            "file_path"
        ] + "\n" + x["cropped_code"]
    if suite == "bird":
        schema = schemas(vault)
        return str(x["question_id"]), schema[x["db_id"]] + "\n" + x[
            "question"
        ] + "\n" + x["evidence"] + "\nReturn SQLite query only."
    if suite.startswith("big"):
        return x["task_id"], x[
            "instruct_prompt"
        ] + "\nReturn complete Python source only."
    return str(x["question_id"]), x["question_content"] + "\n" + x[
        "starter_code"
    ] + "\nReturn complete Python source only."


@functools.cache
def fonts():
    """Build the plotting cache before entering the thread-free candidate worker."""
    program = """import importlib.util, pathlib, json
if importlib.util.find_spec('matplotlib') is None:
    print('{}')
else:
    import matplotlib.pyplot
    print(json.dumps({p.name:p.read_text() for p in pathlib.Path('/tmp/.cache/matplotlib').glob('fontlist*.json')}))
"""
    p = box.run(["python3", "-S", "-c", program], leaf=False)
    if p.returncode:
        raise RuntimeError("font cache setup failed")
    return json.loads(p.stdout)


def invoke(data, db=None):
    if data["mode"] == "big":
        data["fonts"] = fonts()
    mount = [(root / "tools/extra_worker.py", "/opt/w.py")]
    if db:
        mount.append((db, "/input/database.sqlite"))
    p = box.run(
        ["python3", "-S", "/opt/w.py"], stdin=json.dumps(data), mounts=mount, timeout=12
    )
    if p.returncode:
        return {"error": "worker"}
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {"error": "output"}


def evaluate(s, x, answer, dbdir=None):
    ans = answer.strip()
    if not ans:
        return "empty"
    if s == "long":
        return "pass" if ans == x["answer"] else "wrong"
    if s == "repo":
        return "pass" if ans == x["next_line"].strip() else "wrong"
    if s == "bird":
        name = x["db_id"]
        if not dbdir or not re.fullmatch("[a-zA-Z0-9_-]+", name):
            return "database_unavailable"
        db = dbdir / name / (name + ".sqlite")
        if not db.is_file():
            return "database_unavailable"
        ref = invoke(dict(mode="sqlite", source=x["SQL"]), db)
        if type(ref) != list:
            return "reference_error"
        got = invoke(dict(mode="sqlite", source=ans), db)
        if type(got) != list:
            return "invalid"

        def key(y):
            return [tuple(v) for v in y]

        if re.search(r"\border\s+by\b", x["SQL"], re.I):
            ok = key(ref) == key(got)
        else:
            ok = collections.Counter(key(ref)) == collections.Counter(key(got))
        return "pass" if ok else "mismatch"
    if s.startswith("big"):

        def run(src):
            res = invoke(dict(mode="big", source=src, checks=x["test"]))
            return isinstance(res, dict) and res.get("passed") is True

        if not run(x["code_prompt"] + x["canonical_solution"]):
            return "reference_error"
        return "pass" if run(ans) else "test_failure"
    cases = json.loads(x["public_test_cases"]) + literal(x["private_test_cases"])
    if not cases:
        return "no_tests"
    meta = json.loads(x["metadata"] or "{}")
    for case in cases:
        if case["testtype"] == "stdin":
            p = box.run(["python3", "-IS", "-c", ans], stdin=case["input"], timeout=4)
            if p.returncode != 0 or p.stdout.split() != case["output"].split():
                return "mismatch"
        else:
            if not meta.get("func_name"):
                return "unsupported"
            got = invoke(
                dict(
                    mode="call", source=ans, func=meta["func_name"], input=case["input"]
                )
            )
            if got != json.loads(case["output"]):
                return "mismatch"
    return "pass"


def qualify_one(item):
    try:
        ok = invoke(
            dict(
                mode="big",
                source=item["code_prompt"] + item["canonical_solution"],
                checks=item["test"],
            )
        )
        if isinstance(ok, dict) and ok.get("passed"):
            negative = invoke(
                dict(
                    mode="big",
                    source="def task_func(*a, **kw): return None",
                    checks=item["test"],
                )
            )
            state = (
                "qualified"
                if isinstance(negative, dict) and negative.get("passed") is False
                else "inconclusive"
            )
        else:
            state = (
                ok.get("error", "reference_failed")
                if isinstance(ok, dict)
                else "output_error"
            )
    except subprocess.TimeoutExpired:
        state = "timeout"
    return item["task_id"], state


def calibration(s, vault):
    if s not in ("big", "bighard"):
        raise ValueError("only BigCodeBench")
    import concurrent.futures

    with concurrent.futures.ProcessPoolExecutor(max_workers=3) as pool:
        report = dict(pool.map(qualify_one, records(s, vault)))
    return dict(
        suite=s,
        total=len(report),
        states=dict(collections.Counter(report.values())),
        items=report,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("suite", choices=list(SOURCES))
    p.add_argument("mode", choices=["export", "score", "audit", "calibrate"])
    p.add_argument("--vault", type=Path, default=root / "vault")
    p.add_argument("--databases", type=Path)
    p.add_argument("--limit", type=int)
    p.add_argument("--answers", type=Path)
    p.add_argument(
        "--qualified",
        action="store_true",
        help="use frozen BigCodeBench-Hard v0.1.4 subset",
    )
    a = p.parse_args()
    if a.qualified and (a.suite != "bighard" or a.mode == "calibrate"):
        p.error("--qualified applies only to bighard after calibration")
    if a.mode == "calibrate":
        print(json.dumps(calibration(a.suite, a.vault), indent=1))
        return
    if a.mode == "score" and not a.answers:
        p.error("provide --answers JSONL containing id, prompt_hash and output")
    rows = {}
    log = []
    ids = []
    digest = hashlib.sha256()
    if a.answers:
        for r in map(json.loads, a.answers.read_text().splitlines()):
            if r["id"] in rows:
                raise ValueError("duplicate answer")
            rows[r["id"]] = r
    source = records(a.suite, a.vault)
    if a.qualified:
        statuses = json.loads((root / "results/v2/bighard-controls.json").read_text())[
            "items"
        ]
        source = (t for t in source if statuses[t["task_id"]] == "qualified")
    for x in itertools.islice(source, a.limit):
        i, q = row(a.suite, x, a.vault)
        if i in ids:
            raise ValueError("duplicate task")
        sig = hashlib.sha256(q.encode()).hexdigest()
        digest.update(json.dumps([i, sig]).encode())
        ids.append(i)
        if a.mode == "export":
            print(json.dumps(dict(id=i, prompt=q, prompt_hash=sig), ensure_ascii=False))
        elif a.mode == "score" and i in rows:
            if rows[i]["prompt_hash"] != sig:
                raise ValueError("wrong prompt digest")
            try:
                state = evaluate(a.suite, x, rows[i]["output"], a.databases)
            except subprocess.TimeoutExpired:
                state = "timeout"
            log.append((i, state))
    if not ids or set(rows) - set(ids):
        raise ValueError("unknown or empty set")
    if a.mode != "export":
        out = dict(
            tasks=len(ids), digest=digest.hexdigest(), official=False, suite=a.suite
        )
        if a.mode == "score":
            out.update(normalize(ids, log))
        print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

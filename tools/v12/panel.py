"""Freeze before calls. Collection sees prompts only. Never open the reserve packet."""

import argparse, json, time, subprocess, os, re, sys
from pathlib import Path
from v6.seal import private, unique
from v8 import trial, blind
from v8.evidence import unpack
from v12.events import (
    D,
    CMU,
    HEADER,
    PROMPTS,
    TASKS,
    MODELS,
    bank,
    repair,
    refresh,
    metric,
    baseline,
)
from v11.core import require, read, digest, encode, sha, output

PLAN = D / "panel.json"
SOURCES = ["events.py", "panel.py"]


def fingerprint():
    return {
        str(p): digest(p)
        for p in [
            *[Path("tools/v12") / s for s in SOURCES],
            Path("tools/v8/trial.py"),
            Path("tools/v8/worker.py"),
            Path("tools/v8/blind.py"),
        ]
    }


def prompt(k):
    return HEADER + PROMPTS[k]


def prepare(root):
    data = unpack(
        root / "packets/trial.bin",
        root / "keys/trial.key",
        digest(root / "packets/trial.bin"),
    )
    tasks = json.loads(data["events.json"], object_pairs_hook=unique)
    require(set(tasks) == set(TASKS[:-1]))
    for k, rows in tasks.items():
        require(len(rows) == 48)
        for r in rows:
            if k == "swap":
                require(metric(k, r["y"], r["y"]) == 1)
            else:
                require(r["y"] == (repair if k == "repair" else refresh)(r["x"]))
    tasks["bank"] = bank()
    require(len(tasks["bank"]) == 29)
    tags = [sha(encode(r["x"])) for rows in tasks.values() for r in rows]
    require(len(set(tags)) == len(tags))
    return tasks


def freeze(root):
    sets = prepare(root)
    meta = read(root / "audit.json")
    require(meta["unique"] == 240 and meta["generator"] == digest(root / "author.py"))
    return dict(
        files=fingerprint(),
        models=list(MODELS),
        budget=trial.BUDGET,
        reasoning="medium",
        quickjs=dict(milliseconds=50, MiB=8, passes=2),
        source=meta,
        public_measurements=digest(CMU),
        rotation=[
            [k, MODELS[(i + j) % len(MODELS)]]
            for i, k in enumerate(TASKS)
            for j in range(len(MODELS))
        ],
        packets={
            n: digest(root / "packets" / f"{n}.bin") for n in ("trial", "reserve")
        },
        metric="Three exact task rates + bank top-two capture fraction, separate. Pair by task only. No aggregate rank.",
        invalid="Missing trial: null, exclude unmatched task. Invalid function, unstable or wrong case: zero credit.",
        tests="Two-sided exact sign flip on paired per-task means, Holm across model pairs. Descriptive only.",
        tasks={
            k: dict(
                prompt=sha(prompt(k).encode()),
                examples=len(v),
                cases=sha(encode(v)),
                groups=[t["group"] for t in v],
                control=[metric(k, t["y"], baseline(k, t["x"])) for t in v],
            )
            for k, v in sets.items()
        },
        rankable=False,
        enterprise="pending",
    )


def collect(root):
    import concurrent.futures

    plan = read(PLAN)
    require(
        fingerprint() == plan["files"]
        and plan["models"] == list(MODELS)
        and plan["budget"] == trial.BUDGET
    )
    dest = root / "calls"
    require(dest.stat().st_mode & 0o077 == 0 and not list(dest.iterdir()))
    blind.exclusive(dest / "plan.json", PLAN.read_bytes())
    # One independent process per model, one turn per task. No retries or fallback model.
    for k in TASKS:
        jobs = [m for name, m in plan["rotation"] if name == k]
        require(sorted(jobs) == sorted(MODELS))
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:

            def submit(m):
                p = subprocess.run(
                    [sys.executable, "-m", "v12.panel", "one", str(root), k, m],
                    timeout=305,
                )
                return p.returncode

            codes = list(pool.map(submit, jobs))
            if any(codes):
                raise RuntimeError("panel stopped at subscription or execution guard")


def one(root, k, m):
    require(m in MODELS and k in TASKS)
    dest = root / "calls"
    require((dest / "plan.json").read_bytes() == PLAN.read_bytes())
    p = read(PLAN)
    require(
        p["files"] == fingerprint()
        and sha(prompt(k).encode()) == p["tasks"][k]["prompt"]
    )
    trial.MODEL = m
    q = trial.quota()
    require(q["ordinaryUsageAllowed"] is True and q["model_available"] == m)
    receipt = dict(
        requested=m,
        task=k,
        prompt=p["tasks"][k]["prompt"],
        covered=True,
        started=time.time_ns(),
    )
    base = dest / f"{k}-{m}"
    blind.exclusive(str(base) + ".request", encode(receipt))
    r = trial.call(prompt(k))
    blind.exclusive(str(base) + ".response", encode(r))
    print(k, m, r["status"], flush=True)


def executable(code):
    require(type(code) == str and 0 < len(code) <= 32000)
    match = re.fullmatch(
        r"```(?:javascript|js)?\s*\n(.*?)\n```", code.strip(), re.I | re.S
    )
    return match[1] if match else code


def judge(k, rows, code):
    out = []
    invalid = unstable = 0
    for row in rows:
        a, b = [blind.guest(code, [row["x"]]) for _ in range(2)]
        if "outputs" not in a or "outputs" not in b:
            invalid += 1
            out.append(0)
            continue
        try:
            if encode(a) != encode(b):
                unstable += 1
                out.append(0)
                continue
            v = metric(k, row["y"], a["outputs"][0])
        except (TypeError, ValueError, OverflowError):
            v = None
        if v is None:
            invalid += 1
            v = 0
        out.append(v)
    return dict(points=out, invalid=invalid, unstable=unstable)


def evaluate(root):
    require(freeze(root) == read(PLAN))
    tasks = prepare(root)
    dest = root / "calls"
    require((dest / "plan.json").read_bytes() == PLAN.read_bytes())
    results = {}
    for k, m in read(PLAN)["rotation"]:
        path = str(dest / f"{k}-{m}")
        rec = read(path + ".request")
        r = read(path + ".response")
        require(
            rec["covered"]
            and rec["requested"] == m
            and rec["task"] == k
            and rec["prompt"] == sha(prompt(k).encode())
        )
        result = dict(
            receipt=sha(encode([rec, r])),
            request=rec,
            status=r["status"],
            seconds=r["seconds"],
            tokens=r.get("tokens"),
        )
        if r["status"] == "ok":
            result["source"] = sha(r["text"].encode())
            try:
                code = executable(r["text"])
            except ValueError:
                code = None
            if code is None:
                result.update(
                    points=[0] * len(tasks[k]), invalid=len(tasks[k]), unstable=0
                )
            else:
                result.update(judge(k, tasks[k], code))
        results.setdefault(m, {})[k] = result
    return dict(plan=digest(PLAN), models=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["freeze", "collect", "evaluate", "one", "prompt", "score"]
    )
    parser.add_argument("root")
    parser.add_argument("extra", nargs="*")
    a = parser.parse_args()
    if a.action == "prompt":
        print(prompt(a.root))
        sys.exit()
    os.umask(0o077)
    root = private(a.root)
    if a.action == "freeze":
        output(freeze(root))
    if a.action == "collect":
        collect(root)
    if a.action == "one":
        one(root, *a.extra)
    if a.action == "evaluate":
        output(evaluate(root))
    if a.action == "score":
        k, src = a.extra
        require(freeze(root) == read(PLAN))
        output(judge(k, prepare(root)[k], executable(Path(src).read_text())))

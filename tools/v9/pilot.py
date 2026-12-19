"""Explicit opt-in measurement. Only the task schema goes to the model. No dataset or holdout leaves the host."""

import argparse, json, os
from pathlib import Path
from v8 import trial
from v9.challenge import PROMPTS, HEADER, score, prepare, evaluate
from v6.seal import encode, require, sha

PUB = Path("results/v9")
PLAN = Path("data/v9/protocol.json")
TASKS = tuple(PROMPTS)


def dump(x):
    return (
        json.dumps(x, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)
        + "\n"
    )


def freeze():
    tasks = {}
    for name in TASKS:
        inputs, y, controls, meta = prepare(name)
        tasks[name] = dict(
            input_hash=sha(encode(inputs)),
            target_hash=sha(encode(y)),
            n=len(y),
            prompt_hash=sha((HEADER + PROMPTS[name]).encode()),
            info=meta,
            controls={k: score(name, inputs, y, v) for k, v in controls.items()},
        )
    return dict(
        tasks=tasks,
        model=trial.MODEL,
        budget=trial.BUDGET,
        reasoning="medium",
        axes={
            "repair": "exact",
            "controller": "mcx.geomean",
            "etch": "ap",
            "cmp": "mae",
        },
        order=list(TASKS),
        comparative_ranking=False,
        enterprise="pending",
    )


def load_task(name):
    inputs, y, *_ = prepare(name)
    lock = json.loads(PLAN.read_text())["tasks"][name]
    require(
        sha(encode(inputs)) == lock["input_hash"]
        and sha(encode(y)) == lock["target_hash"]
    )
    require(lock["prompt_hash"] == sha((HEADER + PROMPTS[name]).encode()))
    return inputs, y


def pilot(root):
    require(not root.resolve().is_relative_to(Path.cwd().resolve()))
    require(not root.exists() and json.loads(PLAN.read_text()) == freeze())
    os.umask(0o077)
    root.mkdir(mode=0o700)
    (root / "manifest").write_bytes(PLAN.read_bytes())
    for name in TASKS:
        quota = trial.quota()
        require(
            quota["ordinaryUsageAllowed"] and quota["model_available"] == trial.MODEL
        )
        record = trial.call(HEADER + PROMPTS[name])
        (root / (name + ".json")).write_bytes(encode(record))
        print(name, record["status"], flush=True)


def release(root):
    require((root / "manifest").read_bytes() == PLAN.read_bytes())
    results = {}
    for name in TASKS:
        r = json.loads((root / (name + ".json")).read_text())
        row = {
            k: r[k]
            for k in ("status", "tokens", "seconds", "response_sha256")
            if k in r
        }
        if r["status"] == "ok":
            a, y = load_task(name)
            row["source_hash"] = sha(r["text"].encode())
            try:
                p, metrics = evaluate(name, a, y, r["text"])
                require(evaluate(name, a, y, r["text"])[0] == p)
                row.update(predictions=p, metrics=metrics)
            except (ValueError, TypeError, OverflowError):
                row["status"] = "invalid_or_unstable"
        results[name] = row
    return dict(
        manifest=sha(PLAN.read_bytes()),
        providers={name: results if name == "OpenAI" else None for name in trial.WIRES},
    )


def replay():
    require(freeze() == json.loads(PLAN.read_text()))
    data = json.loads((PUB / "pilot.json").read_text())
    require(data["manifest"] == sha(PLAN.read_bytes()))
    for name, row in data["providers"]["OpenAI"].items():
        if row["status"] == "ok":
            a, y = load_task(name)
            require(score(name, a, y, row["predictions"]) == row["metrics"])


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="action", required=True)
    for name in ("freeze", "replay"):
        sub.add_parser(name)
    for name in ("measure-subscription", "release"):
        p = sub.add_parser(name)
        p.add_argument("private", type=Path)
    for name in ("prompt", "grade"):
        p = sub.add_parser(name)
        p.add_argument("task", choices=TASKS)
        if name == "grade":
            p.add_argument("src", type=Path)
    arg = ap.parse_args()
    if arg.action == "freeze":
        print(dump(freeze()), end="")
    elif arg.action == "replay":
        replay()
        print("v9 calibration replay OK")
    elif arg.action == "measure-subscription":
        pilot(arg.private)
    elif arg.action == "release":
        print(dump(release(arg.private)), end="")
    elif arg.action == "prompt":
        print(HEADER + PROMPTS[arg.task])
    elif arg.action == "grade":
        a, y = load_task(arg.task)
        src = arg.src.read_text()
        pred, metrics = evaluate(arg.task, a, y, src)
        require(evaluate(arg.task, a, y, src)[0] == pred)
        print(dump(metrics), end="")


if __name__ == "__main__":
    main()

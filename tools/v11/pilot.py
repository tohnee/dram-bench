"""Local, opt-in one-shot trials. Only a schema crosses the boundary. The reserve is never opened."""

from pathlib import Path
import argparse, json, os
from v11 import curves, wafer
from v11.core import D, R, output, require, read, encode, digest, sha
from v8 import trial, blind
from v6.seal import private

TASKS = {"curves": curves, "wafer": wafer}
HEADER = """Return only JavaScript source for function solve(x) in QuickJS ES2020. Deterministic. No tools, network, randomness, clock, console, markdown or external libraries. One call per batch, 50ms CPU, 8 MiB. Return an array, one prediction per query in original order. """
PROMPT = {
    "curves": """Predict positive measured mean system latency in ns for a new CPU model for DDR5 or HBM2 memory (x.family). Minimize mean absolute error averaged equally over held CPU models. x.train is a list of two or four platforms. Each platform is an array of several dozen [normalized load = achieved GB/s divided by nominal bandwidth, read fraction, measured latency ns] bin medians over a memory sweep. x.query is up to 80 [normalized load, read fraction] measurements from a new platform, not necessarily covering its full load range. Hardware and saturation points can differ, no target labels available.""",
    "wafer": """Classify real wafer failure maps from new manufacturing lots (one labeled unique map per lot). Maximize macro recall. x.train has up to 24 [features,label] pairs per class (some very rare) from other lots. x.query has up to 32 feature arrays. Return integers 0 none,1 Loc,2 Edge-Loc,3 Center,4 Edge-Ring,5 Scratch,6 Random,7 Donut,8 Near-full. Features: overall failed die fraction, four failed fractions by increasing squared-radius rings (cuts 0.40,0.75,0.90 in normalized [-1,1]^2), mean failed x, mean failed y, covariance eigenvalue difference divided by trace for failed coordinates, fraction of four-neighbor pairs also failed per failed die. Last four zero if no failures. Labels imbalanced.""",
}
PLAN = D / "protocol.json"


def prepare(k, root):
    return TASKS[k].prepare()[:3]


def freeze(root):
    tasks = {}
    for k, module in TASKS.items():
        x, y, controls = prepare(k, root)
        tasks[k] = dict(
            input_hash=sha(encode(x)),
            label_hash=sha(encode(y)),
            batches=len(x),
            schema_hash=sha((HEADER + PROMPT[k]).encode()),
            controls={n: module.score(y, v) for n, v in controls.items()},
            module_hash=digest(Path(module.__file__)),
        )
    return dict(
        tasks=tasks,
        model=trial.MODEL,
        budget=trial.BUDGET,
        reasoning="medium",
        order=list(TASKS),
        primary=["curves.macro_mae_ns", "wafer.balanced_accuracy"],
        extractor=digest(Path(wafer.__file__).with_name("wafer_source.py")),
        runner=digest(Path(__file__)),
        enterprise="pending",
        rankable=False,
    )


def collect(root):
    dest = private(root / "calls")
    require(not dest.exists() and freeze(root) == read(PLAN))
    os.umask(0o077)
    dest.mkdir(mode=0o700)
    (dest / "plan").write_bytes(PLAN.read_bytes())
    for k in TASKS:
        q = trial.quota()
        require(q["ordinaryUsageAllowed"] and q["model_available"] == trial.MODEL)
        rec = trial.call(HEADER + PROMPT[k])
        (dest / (k + ".json")).write_bytes(encode(rec))
        print(k, rec["status"], flush=True)


def run(code, x):
    require(isinstance(code, str) and 0 < len(code) <= 32000)
    answers = []
    for i in range(0, len(x), 8):
        r = blind.guest(code, x[i : i + 8])
        require("outputs" in r)
        answers.extend(r["outputs"])
    return answers


def evaluate(root):
    require(
        (root / "calls/plan").read_bytes() == PLAN.read_bytes()
        and freeze(root) == read(PLAN)
    )
    results = {}
    for k, module in TASKS.items():
        r = read(root / "calls" / (k + ".json"))
        row = {
            i: r[i]
            for i in ("status", "tokens", "seconds", "response_sha256")
            if i in r
        }
        if r["status"] == "ok":
            code = r["text"]
            row["source_hash"] = sha(code.encode())
            x, y, _ = prepare(k, root)
            try:
                p = run(code, x)
                require(p == run(code, x))
                row["metrics"] = module.score(y, p)
                row["predictions"] = p
            except (ValueError, TypeError, OverflowError):
                row["status"] = "invalid_or_unstable"
        results[k] = row
    return dict(
        plan=digest(PLAN),
        providers={i: results if i == "OpenAI" else None for i in trial.WIRES},
    )


def replay():
    p = read(PLAN)
    r = read(R / "pilot.json")
    require(r["plan"] == digest(PLAN) and freeze(None) == p)
    for k in TASKS:
        x, y, c = prepare(k, None)
        a = p["tasks"][k]
        require(a["input_hash"] == sha(encode(x)) and a["label_hash"] == sha(encode(y)))
        require(a["controls"] == {n: TASKS[k].score(y, v) for n, v in c.items()})
        row = r["providers"]["OpenAI"][k]
        if row["status"] == "ok":
            require(row["metrics"] == TASKS[k].score(y, row["predictions"]))
    return {"public_recomputed": list(TASKS), "private": "not opened"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "op", choices=("freeze", "collect", "evaluate", "replay", "verify-local")
    )
    ap.add_argument("root", nargs="?", type=Path)
    args = ap.parse_args()
    if args.op == "replay":
        output(replay())
    else:
        root = private(args.root)
        if args.op == "collect":
            collect(root)
        elif args.op == "freeze":
            output(freeze(root))
        elif args.op == "evaluate":
            output(evaluate(root))
        else:
            require(evaluate(root) == read(R / "pilot.json"))
            print("Local responses, labels and metrics verified")

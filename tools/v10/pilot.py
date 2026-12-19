"""Local, opt-in one-shot trials. Only a schema crosses the boundary. The reserve is never opened."""

from pathlib import Path
import argparse, json, os
from v10 import isolate, transfer, phm
from v10.core import D, R, output, require, read, encode, digest, sha
from v8 import trial, blind
from v6.seal import private

TASKS = {"isolate": isolate, "transfer": transfer, "phm": phm}
HEADER = """Return only JavaScript source for function solve(x) in QuickJS ES2020. Deterministic. No tools, network, randomness, clock, console, markdown or external libraries. One call per batch, 50ms CPU, 8 MiB. x.train is an array of [features, target] pairs. x.query is an array of unlabeled feature arrays. Return an array, one prediction per query in original order. All queries use held-out equipment or products. """
PROMPT = {
    "isolate": """Diagnose DRAM faults. 20 anonymous stress probes per module give integer failing counts out of 96 (some query values null for missing probes). Inputs may shift by product, background and severity. 90 demonstrations from three designs: targets [] for clean or [j] for one of 6 different defects j=0..5. A batch of 33 different modules of a new design includes healthy, single and simultaneous pairs of defects (no pairs in train); defects may raise counts on overlapping probes with saturation. Infer a sorted array of 0, 1 or 2 unique indices for each. Maximize exact set accuracy; do not assume the order of conditions.""",
    "transfer": """Predict DDR3L retention errors. Features [supply volts, refresh interval ms, fraction of runs with at least one bit error at 20 deg C]. Each training target is the measured fraction with errors at 70 deg C for the same DIMM and setting. All hot observations for the new vendor are held out. One query batch covers the settings of one new DIMM. Predict probabilities [0,1] minimizing mean absolute error on the fractions averaged per DIMM. Several hundred training settings; no expensive fits.""",
    "phm": """Rank ion etch tool FlowCool shutdown risk for the NEXT 86400 time units. Training is a case-control sample of 120 alarm windows and 120 no-alarm windows from other tools at earlier times. Labels 0 or 1. Features from preceding window: number of occupied bins (up to 24), observation count, then for each of flow, pressure, ion gauge pressure, beam current: mean of bin means, mean within-bin standard deviation, min, max. Sensors standardized upstream. Score each query with a continuous number [0,1] comparable across calls (24 queries or fewer), maximizing aggregate average precision. Prevalence in the held set can differ. Do not rank normalize per batch.""",
}
PLAN = D / "protocol.json"


def prepare(k, root):
    return TASKS[k].prepare(root) if k == "isolate" else TASKS[k].prepare()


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
        primary=["isolate.full.exact", "transfer.module_macro_mae", "phm.all_modes.ap"],
        packet_manifest=digest(D / "packets.json"),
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
                if k != "isolate":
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
    require(r["plan"] == digest(PLAN))
    for k in ("transfer", "phm"):
        x, y, c = prepare(k, None)
        a = p["tasks"][k]
        require(a["input_hash"] == sha(encode(x)) and a["label_hash"] == sha(encode(y)))
        require(a["controls"] == {n: TASKS[k].score(y, v) for n, v in c.items()})
        row = r["providers"]["OpenAI"][k]
        if row["status"] == "ok":
            require(row["metrics"] == TASKS[k].score(y, row["predictions"]))
    return {"public_recomputed": ["transfer", "phm"], "private": "not opened"}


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

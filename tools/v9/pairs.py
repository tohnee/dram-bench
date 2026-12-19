"""A/B reversal controls for three local checkpoints. Independent of the JS pilot."""

import argparse, hashlib, json, random, statistics, subprocess, sys
from pathlib import Path
from v6.seal import encode, sha, require
from v9.challenge import features
from v9.controller import V, traces
from v9.pilot import PLAN, PUB, dump
from weights import MODELS


def profiles():
    keys = json.loads(PLAN.read_bytes())["tasks"]["controller"]["info"]["keys"][:12]
    return {
        k: features(raw)[:6]
        for k, raw, h in traces(V / "mcx/TestSuites/RegressionSuite.tar")
        if k in keys
    }


def questions(facts):
    cases = []
    spec = json.loads((PUB / "spec.json").read_bytes())["cases"]
    for i, (part, item) in enumerate(sorted(spec.items())):
        for j, (timing, point) in enumerate(sorted(item["points"].items())):
            good = int(point["upstream"])
            wrong = good + (1 if (i + j) % 2 else -1)
            q = f"DRAM clock {item['mhz']} MHz. Minimum {timing} = {point['ns']} ns. Choose the smallest safe integer number of clock cycles."
            cases.append(("timing", part, q, str(good), str(wrong)))
    raw = json.loads((PUB / "controller.json").read_bytes())
    for key, f in sorted(facts.items()):
        q = (
            "Estimate which DDR4-3200AA mapping finishes issuing this trace sooner under Ramulator2, "
            "4 channels, 2 ranks, open row, FRFCFS. Features [requests, store fraction, unique block fraction, "
            "unique 8KiB page fraction, adjacent same page fraction, adjacent sequential fraction] = "
            + str([round(a, 6) for a in f])
        )
        a, b = (raw[key]["policies"][k]["cycles"] for k in ("open", "open_xor"))
        require(a != b)
        labels = ["RoBaRaCoCh", "MOP4CLXOR"]
        if a > b:
            labels.reverse()
        cases.append(("mapping", key, q, *labels))
    items = []
    gold = {}
    for i, (kind, cluster, q, good, bad) in enumerate(cases):
        for j, options in enumerate(((good, bad), (bad, good))):
            tag = sha(encode([i, j, "v9-order"]))[:16]
            gold[tag] = (i, kind, cluster, "AB"[j])
            items.append(
                {
                    "id": tag,
                    "prompt": q
                    + "\nA. "
                    + options[0]
                    + "\nB. "
                    + options[1]
                    + "\nReply A or B only.",
                }
            )
    random.Random(2012).shuffle(items)
    return items, gold


def grade(gold, answers):
    require(len(answers) == len(gold) and {a["id"] for a in answers} == set(gold))
    summary = {}
    for task in ("timing", "mapping"):
        paired = {}
        for a in answers:
            i, kind, group, y = gold[a["id"]]
            require(a["choice"] in ("A", "B"))
            if kind == task:
                paired.setdefault(i, []).append(a["choice"] == y)
        require(all(len(x) == 2 for x in paired.values()))
        summary[task] = dict(
            pairs=len(paired),
            correct=sum(sum(x) for x in paired.values()),
            both=sum(all(x) for x in paired.values()),
            neither=sum(not any(x) for x in paired.values()),
            position_locked=sum(sum(x) == 1 for x in paired.values()),
        )
    return summary


def run(dest):
    dest.mkdir(parents=True, exist_ok=False)
    facts = profiles()
    items, gold = questions(facts)
    p = dest / "prompts.json"
    p.write_bytes(encode(items))
    rows = {}
    for name, _, h in MODELS:
        w = Path("weights") / (name.lower() + "-q4_k_m.gguf")
        with w.open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == h)
    subprocess.run(
        [sys.executable, "tools/v6/infer.py", str(dest)], check=True, stdout=sys.stderr
    )
    for model, _, h in MODELS:
        info, *answers = map(
            json.loads,
            (dest / (model.lower() + "-q4_k_m.jsonl")).read_text().splitlines(),
        )
        require(info["weights"] == h and info["input_sha256"] == sha(encode(items)))
        rows[model] = dict(info=info, answers=answers, summary=grade(gold, answers))
    return {"profiles": facts, "local": rows}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("output", type=Path)
    print(dump(run(ap.parse_args().output)), end="")

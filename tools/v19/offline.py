"""Local, single-token diagnostic. Never promoted to witness or program credit."""

import json
import os
import random
import secrets
import subprocess
import sys
import time
from pathlib import Path

from v6.seal import private
from v8.blind import exclusive
from v11.core import digest, encode, output, read, require, sha

from . import panel, score, tasks

BRIEF = {
    "ddr": "Is query legal at ticks[0]? Prefix ACT [time,op,group,bank]. Limits [RD same bank,ACT same group,ACT different group,fifth ACT from first] are minimum gaps. Check all applicable.",
    "chain": "Is ticks[0] legal? params=[CWL,BL,RTP,WR,WTRL,RP]. k=1 DDR5 else 2. Earliest RDA = actual WR + k*(CWL+BL+max(WR-RTP,WTRL)). Other earliest = actual RDA + k*(RTP+RP) plus (1-k for ACT, 1 otherwise).",
    "bank": "Is request INDEX ZERO served by deadline inclusive? requests=[arrival,ready]. Each cycle from 0 excluding stall, serve lowest remaining index with both times at most that cycle.",
    "state": "Do the two SDCs match? All six parameter-to-command bindings must agree. Ignore line order and equivalent decimals.",
    "circuit": "Is supply>0 AND high>800 AND low<200 AND 0<delay<1000 AND 400<z<600?",
}


def batch(seed):
    rng = random.Random(seed)
    rows = tasks.make(seed, "challenge")
    key = {}
    prompts = []
    for k in tasks.ENGINEERING:
        cases = score.bundles(
            [r for r in rows if r["x"]["kind"] == k and r["mode"] == "opposite"]
        )
        for i, pair in enumerate(rng.sample(cases, 4)):
            for j, r in enumerate(pair):
                for rev in (False, True):
                    uid = f"{rng.getrandbits(96):024x}"
                    options = "A=no B=yes" if rev else "A=yes B=no"
                    prompt = (
                        BRIEF[k]
                        + "\n"
                        + encode(r["x"]).decode()
                        + "\n"
                        + options
                        + ". Reply A or B only."
                    )
                    prompts.append({"id": uid, "prompt": prompt})
                    key[uid] = {
                        "kind": k,
                        "pair": i,
                        "index": j,
                        "flip": rev,
                        "target": "A" if r["y"][0] != rev else "B",
                        "input": sha(encode(r["x"])),
                    }
    rng.shuffle(prompts)
    return prompts, key


def metrics(key, answers):
    require(key.keys() == answers.keys() and set(answers.values()) <= {"A", "B"})
    summary = {}
    for kind in tasks.ENGINEERING:
        part = sorted(
            [i for i, r in key.items() if r["kind"] == kind],
            key=lambda i: (key[i]["pair"], key[i]["index"], key[i]["flip"]),
        )
        hits = [int(answers[i] == key[i]["target"]) for i in part]
        require(len(hits) == 16)
        summary[kind] = {
            "n": 16,
            "correct": sum(hits),
            "both_orders": sum(all(hits[i : i + 2]) for i in range(0, 16, 2)),
            "all_four": sum(all(hits[i : i + 4]) for i in range(0, 16, 4)),
            "pairs": 4,
            "hit_groups": [sum(hits[i : i + 4]) for i in range(0, 16, 4)],
        }
    return summary


def prepare(root):
    require(not root.stat().st_mode & 0o077 and not list(root.iterdir()))
    weights = {p.name: digest(p) for p in sorted(Path("weights").glob("*.gguf"))}
    require(len(weights) == 3)
    plan = {
        "weights": weights,
        "rounds": 3,
        "quota": "one token AB, both polarities, 512 context per invocation, fresh engine per round",
        "sources": panel.protocol()["files"]
        | {k: digest(Path("tools") / k) for k in ["v6/infer.py", "v19/offline.py"]},
        "mode": "local next-token diagnostic only",
        "rankable": False,
        "extra_spend": 0,
        "packets": [],
        "frozen_ns": time.time_ns(),
    }
    for index in range(3):
        folder = root / str(index)
        folder.mkdir(mode=0o700)
        q, key = batch(secrets.randbits(128))
        exclusive(folder / "prompts.json", encode(q))
        exclusive(root / f"{index}.key", encode(key))
        plan["packets"].append([sha(encode(q)), sha(encode(key))])
    exclusive(root / "local.json", encode(plan))
    output({"plan": digest(root / "local.json")})


def check(root, pin):
    require(digest(root / "local.json") == pin)
    p = read(root / "local.json")
    for k, h in p["sources"].items():
        require(digest(Path("tools") / k) == h)
    for j, (q, a) in enumerate(p["packets"]):
        require(
            q == digest(root / str(j) / "prompts.json")
            and a == digest(root / f"{j}.key")
        )
    return p


def run(root, pin):
    p = check(root, pin)
    require(
        p["weights"]
        == {w.name: digest(w) for w in sorted(Path("weights").glob("*.gguf"))}
    )
    exclusive(root / "begin", encode(time.time_ns()))
    for index in range(3):
        subprocess.run(
            [sys.executable, "tools/v6/infer.py", str(root / str(index))], check=True
        )
    exclusive(
        root / "receipts",
        encode(
            {
                str(path.relative_to(root)): digest(path)
                for path in root.glob("*/*.jsonl")
            }
        ),
    )


def report(root, pin):
    p = check(root, pin)
    receipts = read(root / "receipts")
    rounds = []
    unique = set()
    for i in range(3):
        key = read(root / f"{i}.key")
        unique.update(r["input"] for r in key.values())
        block = {}
        for name, h in p["weights"].items():
            path = root / str(i) / (Path(name).stem + ".jsonl")
            require(digest(path) == receipts[str(path.relative_to(root))])
            header, *rows = map(json.loads, path.read_bytes().splitlines())
            require(
                header["model"] == name
                and header["weights"] == h
                and header["input_sha256"] == p["packets"][i][0]
                and header["cap"] == 1
                and len(rows) == 80
            )
            block[name] = {
                "engine": header["engine"],
                "metrics": metrics(key, {a["id"]: a["choice"] for a in rows}),
            }
        rounds.append(block)
    return {
        "plan": p,
        "pin": pin,
        "receipts": receipts,
        "rounds": rounds,
        "unique_inputs": len(unique),
        "decisions": 720,
        "frontier": dict.fromkeys(panel.VENDORS),
    }


if __name__ == "__main__":
    os.umask(0o077)
    op, folder, *args = sys.argv[1:]
    root = private(folder)
    if op == "prepare":
        prepare(root)
    elif op == "infer":
        run(root, *args)
    elif op == "report":
        output(report(root, *args))
    else:
        raise ValueError(op)

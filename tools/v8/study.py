"""Freeze first, collect with no answer key, then score all registered first attempts."""

import importlib.metadata
import os
import secrets
import subprocess
import time
from pathlib import Path

from v6.seal import digest, encode, private, read, require, sha

from . import blind, trial
from .blind import exclusive

ABSENT = ("Anthropic", "Google", "DeepSeek", "GLM", "Kimi")


def fingerprint():
    return {
        n: sha(Path(__file__).with_name(n).read_bytes())
        for n in ("blind.py", "study.py", "worker.py", "trial.py")
    }


def freeze(directory, items, pin, author):
    d = private(directory)
    order = list(items)
    secrets.SystemRandom().shuffle(order)
    manifest = {}
    for k in order:
        i = items[k]
        message = blind.prompt(i)
        require(len(i["checks"]) == 48 and len(i["examples"]) == 2)
        manifest[k] = {
            "track": i["track"],
            "prompt_sha256": sha(message.encode()),
            "family_sha256": digest(i["family"]),
        }
    require(len(manifest) == len({x["family_sha256"] for x in manifest.values()}))
    require(
        all(sum(m["track"] == t for m in manifest.values()) == 3 for t in blind.TRACKS)
    )
    require(len(order) == 18)
    plan = {
        "study": "private-development-pilot-v1",
        "created_ns": time.time_ns(),
        "bank": pin,
        "tasks": manifest,
        "order": order,
        "config": trial.BUDGET,
        "providers": {"OpenAI": trial.MODEL, **dict.fromkeys(ABSENT)},
        "client": subprocess.check_output(["codex", "--version"], text=True).strip(),
        "quickjs": importlib.metadata.version("quickjs"),
        "code": fingerprint(),
        "author_lock": author,
        "primary": "all examples + all hidden inputs, first valid session only, no retries",
        "missing_rule": "Unscheduled providers remain absent. A timeout, invalid session or partial solution is not a delivery.",
        "eligibility": "subscription only; at least 20% headroom; no paid fallback",
        "automation": False,
        "production": False,
    }
    d.mkdir(mode=0o700)
    for k in order:
        exclusive(d / (k + ".txt"), blind.prompt(items[k]).encode())
    exclusive(d / "plan.json", encode(plan))
    return digest(plan)


def locked(directory, pin):
    d = private(directory)
    p = read(d / "plan.json")
    require(
        digest(p) == pin and p["code"] == fingerprint() and p["config"] == trial.BUDGET
    )
    require(p["providers"] == {"OpenAI": trial.MODEL, **dict.fromkeys(ABSENT)})
    require(p["quickjs"] == importlib.metadata.version("quickjs"))
    return p


def collect(directory, pin, out):
    d = private(directory)
    p = locked(d, pin)
    require(
        subprocess.check_output(["codex", "--version"], text=True).strip()
        == p["client"]
    )
    target = private(out)
    target.mkdir(mode=0o700, exist_ok=True)
    require(not (target / "closed.json").exists())
    for j, k in enumerate(p["order"]):
        name = target / (k + ".json")
        start = target / (k + ".start")
        if name.exists():
            require(start.exists() and read(name)["start"] == digest(read(start)))
            continue
        require(not start.exists())
        msg = (d / (k + ".txt")).read_bytes()
        require(sha(msg) == p["tasks"][k]["prompt_sha256"])
        allowance = trial.quota()
        require(trial.covered(allowance))
        first = {
            "at_ns": time.time_ns(),
            "plan": pin,
            "job": k,
            "model": trial.MODEL,
            "allowance": allowance,
        }
        exclusive(start, encode(first))
        result = trial.call(msg.decode())
        exclusive(
            name,
            encode(
                {"start": digest(first), "ended_ns": time.time_ns(), "response": result}
            ),
        )
        print(
            j + 1,
            len(p["order"]),
            result["status"],
            round(result["seconds"], 1),
            flush=True,
        )
        if result["status"] == "invalid_session":
            raise RuntimeError("inspect transport before further calls; no reattempt")
    lock = {k: digest(read(target / (k + ".json"))) for k in p["order"]}
    exclusive(target / "closed.json", encode(lock))
    return digest(lock)


def review(directory, pin, out, receipt_pin, items):
    d = private(directory)
    p = locked(d, pin)
    target = private(out)
    lock = read(target / "closed.json")
    require(digest(lock) == receipt_pin and set(lock) == set(items) == set(p["tasks"]))
    records = {}
    for k in p["order"]:
        r = read(target / (k + ".json"))
        f = read(target / (k + ".start"))
        require(
            f["job"] == k
            and f["plan"] == pin
            and f["model"] == trial.MODEL
            and trial.covered(f["allowance"])
        )
        require(
            p["created_ns"] <= f["at_ns"] <= r["ended_ns"]
            and r["start"] == digest(f)
            and digest(r) == lock[k]
        )
        require(sha(blind.prompt(items[k]).encode()) == p["tasks"][k]["prompt_sha256"])
        resp = r["response"]
        ok = resp["status"] == "ok"
        if ok:
            u = resp["usage"]
            require(
                u["input_tokens"] + u["output_tokens"]
                == resp["tokens"]
                <= trial.BUDGET["tokens"]
            )
            require(0 < resp["seconds"] <= trial.BUDGET["seconds"])
        g = blind.grade(items[k], resp["text"]) if ok else {}
        records[k] = {
            "delivered": ok and g["passed"],
            "track": items[k]["track"],
            "graded": g,
            "receipt": lock[k],
            "usage": resp.get("usage"),
            "seconds": resp["seconds"],
            "status": resp["status"],
        }
    summary = trial.summarize(
        {k: x["track"] for k, x in items.items()}, {"OpenAI": records}
    )
    return dict(
        summary,
        records=records,
        model=trial.MODEL,
        plan=pin,
        closure=receipt_pin,
        bank=p["bank"],
    )


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["collect", "review"])
    parser.add_argument("dir")
    parser.add_argument("plan_sha256")
    parser.add_argument("out")
    parser.add_argument("--bank")
    parser.add_argument("--key")
    parser.add_argument("--closure")
    args = parser.parse_args()
    os.umask(0o077)
    if args.operation == "collect":
        print(collect(args.dir, args.plan_sha256, args.out))
    else:
        p = locked(args.dir, args.plan_sha256)
        items = blind.opened(args.bank, args.key, p["bank"])
        print(
            encode(
                review(args.dir, args.plan_sha256, args.out, args.closure, items)
            ).decode()
        )


if __name__ == "__main__":
    main()

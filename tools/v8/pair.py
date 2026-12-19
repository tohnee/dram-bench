"""Prospective subscription panel. Offline receipts only, with no calls to any API."""

import json
import math
import os
import sys
from itertools import product

from v6.seal import digest, encode, private, read, require, sha, unique, valid
from v7.panel import WIRES

from . import blind, trial


def register(items, bank, roster):
    require(valid(bank) and items and set(roster) == set(WIRES))
    providers = [p for p in WIRES if roster[p] is not None]
    require(len(providers) >= 2)
    for p in providers:
        cfg = roster[p]
        require(
            set(cfg)
            == {
                "model",
                "snapshot",
                "harness_sha256",
                "tools",
                "subscription_only",
                "balance_fallback",
            }
        )
        require(
            cfg["tools"] is False
            and cfg["subscription_only"] is True
            and cfg["balance_fallback"] is False
        )
        require(
            valid(cfg["harness_sha256"])
            and all(
                type(cfg[f]) == str
                and cfg[f].strip()
                and "latest" not in cfg[f].lower()
                for f in ("model", "snapshot")
            )
        )
    require(len({r["family"] for r in items.values()}) == len(items))
    messages = {k: sha(blind.prompt(i).encode()) for k, i in items.items()}
    setup = {
        "bank": bank,
        "models": roster,
        "budget": trial.BUDGET,
        "messages": messages,
        "tracks": {k: i["track"] for k, i in items.items()},
    }
    pin = digest(setup)
    jobs = {}
    for p, t in product(providers, items):
        job = {"protocol": pin, "provider": p, "item": t, "input_sha256": messages[t]}
        jobs[digest(job)] = job
    plan = dict(setup, jobs=jobs)
    return {"plan": plan, "sha256": digest(plan)}


def report(plan, pin, items, deliveries, root):
    require(
        digest(plan) == pin == register(items, plan["bank"], plan["models"])["sha256"]
    )
    require(deliveries.keys() <= plan["jobs"].keys())
    by = {}
    outcomes = {}
    for key, h in deliveries.items():
        data = private(root) / (key + ".json")
        require(
            not data.is_symlink() and data.is_file() and data.stat().st_size <= 262144
        )
        raw = data.read_bytes()
        require(sha(raw) == h)
        a = json.loads(raw, object_pairs_hook=unique)
        job = plan["jobs"][key]
        p = job["provider"]
        t = job["item"]
        m = plan["models"][p]
        require(
            a["job"] == key
            and a["provider"] == p
            and a["input_sha256"] == job["input_sha256"]
        )
        require(all(a[f] == m[f] for f in ("model", "snapshot", "harness_sha256")))
        require(a["status"] in {"ok", "timeout", "refusal", "transport", "invalid"})
        for k in trial.BUDGET:
            n = a[k]
            require(type(n) in (int, float) and math.isfinite(n) and n >= 0)
            if k in ("turns", "tokens", "tools"):
                require(type(n) == int)
        if a["status"] == "ok":
            require(a["turns"] > 0 and a["tokens"] > 0 and a["seconds"] > 0)
        under = all(a[k] <= bound for k, bound in trial.BUDGET.items())
        graded = (
            blind.grade(items[t], a["source"]) if a["status"] == "ok" and under else {}
        )
        delivered = bool(graded.get("passed"))
        by.setdefault(p, {})[t] = {"delivered": delivered}
        outcomes[key] = {
            "delivered": delivered,
            "within_budget": under,
            "status": a["status"],
            "receipt": h,
        }
    return dict(
        trial.summarize(plan["tracks"], by),
        outcomes=outcomes,
        plan_sha256=pin,
        receipt_sha256=digest(deliveries),
    )


def main(args):
    # Operations may only read from a trustee's directory outside this checkout.
    os.umask(0o077)
    op, bank, key, pin, root, *extra = args
    d = private(root)
    require(d.is_dir())
    items = blind.opened(bank, key, pin)
    if op == "register":
        spec = register(items, pin, read(d / "roster.json"))
        blind.exclusive(d / "plan.json", encode(spec["plan"]))
        return {"plan_sha256": spec["sha256"], "jobs": len(spec["plan"]["jobs"])}
    plan = read(d / "plan.json")
    require(plan["bank"] == pin and digest(plan) == extra[0])
    if op == "release":
        require(register(items, pin, plan["models"])["sha256"] == extra[0])
        dest = d / "candidate"
        dest.mkdir(mode=0o700)
        for i, v in items.items():
            blind.exclusive(dest / (sha(i.encode()) + ".txt"), blind.prompt(v).encode())
        return {"released": len(items), "retire_as_unexposed": True}
    require(op == "review")
    receipt = read(d / "receipts.json")
    require(digest(receipt) == extra[1])
    return report(plan, extra[0], items, receipt, d)


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1:]), indent=2))

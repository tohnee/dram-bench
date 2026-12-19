"""Public order-bias diagnostic and prospective trial accounting. No shared leaderboard."""

import itertools
import json
import math
import random
import subprocess
import sys
import time
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from statistics import mean, median

from v4 import memory
from v6.paired import exact

from weights import MODELS

from .external import R, digest, etch_cases, hbm_cases, number, read, require, save, sha
from .protocol import probes

WIRES = {
    "OpenAI": "responses",
    "Anthropic": "anthropic",
    "Google": "gemini",
    "DeepSeek": "chat",
    "GLM": "chat",
    "Kimi": "chat",
}
BUDGET = {"seconds": 1800, "cost": 20, "tokens": 64000, "calls": 32}
SEED = 731110
P = R / "balanced"


def diagnostic():
    # Deliberately short, open-information prompts. Pair membership isn't an independence claim.
    rng = random.Random(SEED)

    def sample(pools):
        for group in (False, True):
            yield from rng.sample([row for row in pools if row[-1] == group], 5)

    distinct = {}
    for r in probes(SEED):
        if r["kind"] == "minimum":
            distinct[r["rule"]] = r
    for i, r in enumerate(rng.sample(list(distinct.values()), 10)):
        t = r["ticks"][int(i % 2)]
        lo = r["ticks"][1]
        base = r["prefix"][0 if r["rule"] == "tFAW" else -1][0]
        prompt = f"DDR5 {r['speed']} x{r['width']}. Controlling edge at tick {base}. Minimum separation {lo-base} ticks. Other gates satisfied at or after the boundary. Candidate {r['query']} at tick {t}. Is it legal?"
        yield "ddr", r["rule"], prompt, t >= lo
    for i in range(10):
        code = i % 5
        mr = (code << 10) | 0x2003
        phases = [2, 4][i % 2]
        gap = (code + 3 + phases) // phases
        if i < 5:
            gap -= 1
        prompt = f"Controller DDR4. MR6=0x{mr:04x}. Required separation is 4 plus unsigned bits 12:10 of MR6, in DRAM cycles. Is {gap} controller tick(s) at {phases} DRAM cycles per tick sufficient?"
        yield "controller", "mr6", prompt, gap * phases >= 4 + code
    sweep = read(R / "sweep.json")["trace"]
    pool = []
    for r in sweep:
        a, b = r["arrival"]
        lo, hi = [(7450, 9040), (7280, 8930), (7460, 8910)][r["path"]]
        pool.append(
            (
                "eda",
                "path" + str(r["path"]),
                f"Static timing. Allowed inclusive arrival window [{lo},{hi}]. Measured min={a}, max={b}. Are both setup and hold proxies met?",
                a >= lo and b <= hi,
            )
        )
    yield from sample(pool)
    pool = []
    for c in memory.cases(SEED):
        if c["family"] != memory.BIRA:
            continue
        data = memory._payload(c)
        gold = memory.reference(c)
        require(memory.grade(c, gold)["passed"])
        prompt = (
            memory.REPAIR_SPEC.split("Choose a legal plan")[0]
            + json.dumps(data, separators=(",", ":"))
            + " Can all failed cells be covered?"
        )
        pool.append(("device", c["cluster"], prompt, not gold["left"]))
    yield from sample(pool)
    pub, _ = etch_cases()
    # Stratification only by observed lots. Nine observed sites, no access to the hidden 80.
    for j, i in enumerate((0, 3, 5, 8, 10, 12, 15, 18, 19, 22)):
        obs = list(pub.values())[i]["visible"]
        site = [round(z, 3) for x, y, z in obs]
        center = rng.choice(sorted(site)[5:] if j % 2 else sorted(site)[:4])
        other = site.copy()
        other.remove(center)
        med = median(other)
        yield "fab", str(
            8 + (i >= 10) + (i >= 19)
        ), f"Wafer sample. Nine etch values {site}, including a selected site {center}. Is that site strictly above the median of the other eight?", center > med
    _, g, _ = hbm_cases()
    stems = [k.split("/")[1] for k in g if k.startswith("random/")]
    for i, stem in enumerate(stems[:10]):
        a, b = [round(mean(g[pat + "/" + stem]), 2) for pat in ("allzeros", "random")]
        limit = round(100 * (b / a - 1)) + (-2 if i % 2 else 2)
        yield "hbm", (
            "llama" if stem.startswith("bs") else stem
        ), f"HBM2 measurements. Mean power changes from {a} to {b} mW. Is the relative increase at most {limit} percent? Use the former as denominator.", 100 * (
            b / a - 1
        ) <= limit


def pairs(rows):
    rng = random.Random(SEED)
    pub = []
    g = {}
    for i, (track, cluster, question, y) in enumerate(rows):
        require(type(y) == bool)
        for rev in (False, True):
            uid = rng.randbytes(12).hex()
            prompt = (
                question
                + ("\nA. No  B. Yes" if rev else "\nA. Yes  B. No")
                + "\nAnswer A or B only."
            )
            pub.append({"id": uid, "prompt": prompt})
            g[uid] = {
                "track": track,
                "cluster": cluster,
                "pair": i,
                "yes": y,
                "key": "A" if y != rev else "B",
            }
    rng.shuffle(pub)
    return pub, g


def freeze(dest):
    pub, g = pairs(list(diagnostic()))
    require(
        len(g) == 120 and set(Counter(r["track"] for r in g.values()).values()) == {20}
    )
    require(
        len({v["track"] for v in g.values()}) == 6
        and all(
            sum(x["yes"] for x in g.values() if x["track"] == t) == 10
            for t in {x["track"] for x in g.values()}
        )
    )
    dest.mkdir(parents=True, exist_ok=False)
    save(dest / "prompts.json", pub)
    save(dest / "answers.json", g)
    save(
        dest / "lock.json",
        {
            "seed": SEED,
            "n": 60,
            "endpoint": "both label assignments correct",
            "input_sha256": sha((dest / "prompts.json").read_bytes()),
            "key_sha256": digest(g),
            "weights": MODELS,
            "grouping": "mechanism, design, lot or workload within track",
            "trials": 1,
            "context": 512,
            "output": 1,
            "mode": "argmax A/B",
        },
    )


def infer(dest):
    lock = read(dest / "lock.json")
    require(
        sha((dest / "prompts.json").read_bytes()) == lock["input_sha256"]
        and digest(read(dest / "answers.json")) == lock["key_sha256"]
    )
    for name, rev, checksum in MODELS:
        file = Path("weights") / (name.lower() + "-q4_k_m.gguf")
        import hashlib

        with file.open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == checksum)
        out = dest / (name + ".jsonl")
        if out.exists():
            raise FileExistsError(out)
        start = time.monotonic()
        subprocess.run(
            [
                sys.executable,
                "-c",
                "from v6.infer import infer;from pathlib import Path;import sys;infer(*map(Path,sys.argv[1:]))",
                dest / "prompts.json",
                file,
                out,
            ],
            check=True,
            timeout=1800,
        )
        save(
            dest / (name + ".time.json"),
            {"wall_seconds": round(time.monotonic() - start, 3), "cost": None},
        )


def analyze(g, answers):
    require(
        set(answers) <= set(g)
        and all(x in ("A", "B", "abstain") for x in answers.values())
    )
    by = defaultdict(list)
    for i, r in g.items():
        by[r["pair"]].append(i)
    require(all(len(ids) == 2 for ids in by.values()))
    correct = {i: answers.get(i) == r["key"] for i, r in g.items()}
    outcomes = []
    for ids in by.values():
        a, b = ids
        row = g[a]
        require(row["key"] != g[b]["key"] and row["yes"] == g[b]["yes"])
        outcomes.append(
            {
                "pair": row["pair"],
                "track": row["track"],
                "cluster": row["cluster"],
                "both": correct[a] and correct[b],
                "fixed_position": answers.get(a) == answers.get(b)
                and answers.get(a) in ("A", "B"),
                "hits": int(correct[a]) + int(correct[b]),
            }
        )
    return {
        "assigned": len(by),
        "missing": len(g) - len(answers),
        "abstain": list(answers.values()).count("abstain"),
        "calls_correct": sum(correct.values()),
        "paired_correct": sum(r["both"] for r in outcomes),
        "fixed_position": sum(r["fixed_position"] for r in outcomes),
        "outcomes": outcomes,
    }


def holm(ps):
    out = [0] * len(ps)
    last = 0
    for i, j in enumerate(sorted(range(len(ps)), key=ps.__getitem__)):
        last = max(last, min(1, ps[j] * (len(ps) - i)))
        out[j] = last
    return out


def paired(diffs, clusters):
    require(len(diffs) == len(clusters) > 0 and all(x in (-1, 0, 1) for x in diffs))
    sums = Counter()
    for c, x in zip(clusters, diffs):
        sums[c] += x
    return {
        "p": exact(list(sums.values())),
        "difference": mean(diffs),
        "clusters": len(sums),
        "n": len(diffs),
        "wins": diffs.count(1),
        "losses": diffs.count(-1),
    }


def compare(dest):
    lock = read(dest / "lock.json")
    g = read(dest / "answers.json")
    require(
        digest(g) == lock["key_sha256"]
        and sha((dest / "prompts.json").read_bytes()) == lock["input_sha256"]
    )
    expected = [r["id"] for r in read(dest / "prompts.json")]
    require(len(set(expected)) == len(g) and set(expected) == set(g))
    stats = {}
    metrics = {}
    tests = []
    tracks = sorted({r["track"] for r in g.values()})
    for name, rev, checksum in MODELS:
        header, *rows = map(
            json.loads, (dest / (name + ".jsonl")).read_text().splitlines()
        )
        require(
            header["input_sha256"] == lock["input_sha256"]
            and header["weights"] == checksum
            and header["ctx"] == 512
            and header["seed"] == 42
            and header["cap"] == 1
        )
        require([x["id"] for x in rows] == expected)
        require(
            all(
                0 < x["n"] < 512
                and (
                    abs(number(x["margin"])) < 1e-6
                    or x["choice"] == ("A" if x["margin"] > 0 else "B")
                )
                for x in rows
            )
        )
        preds = {x["id"]: x["choice"] for x in rows}
        stats[name] = {}
        for t in tracks:
            sub = {i: x for i, x in g.items() if x["track"] == t}
            a = analyze(sub, {i: preds[i] for i in sub})
            metrics[name, t] = a.pop("outcomes")
            stats[name][t] = a
    for t in tracks:
        for a, b in itertools.combinations(stats, 2):
            ta, tb = metrics[a, t], metrics[b, t]
            diffs = [x["both"] - y["both"] for x, y in zip(ta, tb)]
            tests.append(
                dict(a=a, b=b, track=t, **paired(diffs, [x["cluster"] for x in ta]))
            )
    for row, adjusted in zip(tests, holm([x["p"] for x in tests])):
        row["holm"] = adjusted
    return {
        "analysis": "diagnostic only",
        "scores": stats,
        "cluster_sign_flip": tests,
        "models_ranked": False,
        "always_A": analyze(g, {i: "A" for i in g})["paired_correct"],
        "always_yes": sum(v["yes"] for v in g.values()) // 2,
    }


def jobs(models, items, protocol=None):
    from v6.seal import valid

    require(set(models) == set(WIRES) and items and len(items) == len(set(items)))
    results = []
    for f, wire in WIRES.items():
        info = models[f]
        require(
            info["wire"] == wire
            and valid(info["price_sha256"])
            and all(
                type(info[k]) == str
                and info[k].strip()
                and "latest" not in info[k].lower()
                for k in ("model", "snapshot", "region")
            )
        )
        for track in ("fixed", "native"):
            for i in items:
                for rep in range(3):
                    data = {
                        "protocol": protocol,
                        "model": f,
                        "track": track,
                        "item": i,
                        "rep": rep,
                        "snapshot": info["snapshot"],
                        "config": digest(info),
                        "budget": digest(BUDGET),
                        "seed": SEED + rep,
                    }
                    results.append(dict(id=digest(data), **data))
    random.Random(SEED).shuffle(results)
    return results


def delivery(rows, answers):
    require(rows and len({(r["track"], r["model"]) for r in rows}) == 1)
    assigned = {r["id"] for r in rows}
    require(len(assigned) == len(rows) and answers.keys() <= assigned)
    primary = [r for r in rows if r["rep"] == 0]
    require(primary)
    costs = []
    times = []
    passed = {}
    over = 0
    critical = 0
    status = Counter()
    for row in rows:
        i = row["id"]
        ok = False
        if i in answers:
            a = answers[i]
            require(row["snapshot"] == a["snapshot"])
            require(
                type(a["critical_error"]) == bool
                and type(a["checks"]) == list
                and len(a["checks"]) == 5
                and all(type(v) == bool for v in a["checks"])
            )
            require(a["status"] in ("ok", "refusal", "timeout", "infra", "failed"))
            for k in BUDGET:
                require(number(a[k]) >= 0)
            require(type(a["tokens"]) == type(a["calls"]) == int)
            excess = any(a[k] > v for k, v in BUDGET.items())
            ok = (
                a["status"] == "ok"
                and all(a["checks"])
                and not excess
                and not a["critical_error"]
            )
            costs.append(a["cost"])
            times.append(a["seconds"])
            over += excess
            critical += a["critical_error"]
            status[a["status"]] += 1
        else:
            status["missing"] += 1
        passed[row["item"], row["rep"]] = ok
    n = sum(passed[r["item"], 0] for r in primary)
    primary_cost = sum(answers[r["id"]]["cost"] for r in primary if r["id"] in answers)
    return {
        "first": {r["item"]: passed[r["item"], 0] for r in primary},
        "assigned": len(primary),
        "primary_pass": n,
        "all_attempts": len(rows),
        "status": dict(status),
        "critical": critical,
        "over_budget": over,
        "stable_success": sum(
            all(passed.get((r["item"], k)) for k in range(3)) for r in primary
        ),
        "reported_spend": sum(costs),
        "cost_per_success": (
            primary_cost / n if n and all(r["id"] in answers for r in primary) else None
        ),
        "p50_seconds": median(times) if times else None,
        "p95_seconds": (
            sorted(times)[math.ceil(len(times) * 0.95) - 1] if times else None
        ),
        "automation_eligible": False,
    }


def example_plan():
    # The only demonstration data are local calibration IDs. No guessed provider snapshots.
    g = read(P / "answers.json")
    prompts = {r["id"]: r["prompt"] for r in read(P / "prompts.json")}
    events = {}
    for i, x in g.items():
        key = f"case-{x['pair']:02}"
        row = events.setdefault(
            key, {"domain": x["track"], "cluster": x["cluster"], "prompts": []}
        )
        row["prompts"].append(i)
    for row in events.values():
        row["artifact"] = digest([prompts[k] for k in row["prompts"]])
    models = {
        f: {
            "model": "fixture-" + f,
            "snapshot": "offline-example",
            "region": "offline",
            "wire": w,
            "price_sha256": digest("simulation only"),
            "reasoning": "fixed",
            "native_harness": digest(["fixture", f]),
        }
        for f, w in WIRES.items()
    }
    return {
        "scope": "simulation",
        "events": events,
        "models": models,
        "fixed_harness": digest("fixture"),
        "documents": digest("closed"),
        "network": "off",
    }


def register(config):
    from v6.seal import valid

    config = deepcopy(config)
    require(not (config.keys() & {"items", "jobs", "budget"}))
    events = config["events"]
    items = sorted(events)
    require(config["scope"] in ("simulation", "public", "held-out"))
    require(
        valid(config["fixed_harness"])
        and valid(config["documents"])
        and config["network"] in ("off", "restricted")
    )
    require(
        all(
            x.strip()
            and valid(r["artifact"])
            and r["domain"].strip()
            and r["cluster"].strip()
            for x, r in events.items()
        )
    )
    require(len(items) == len({x["artifact"] for x in events.values()}))
    for r in config["models"].values():
        require(valid(r["native_harness"]) and r["reasoning"].strip())
        if config["scope"] != "simulation":
            require("fixture" not in r["model"] and "offline" not in r["snapshot"])
    protocol = digest(config)
    plan = dict(
        config,
        items=items,
        budget=BUDGET.copy(),
        jobs=jobs(config["models"], items, protocol),
    )
    return {"plan": plan, "sha256": digest(plan)}


def receipts(root, answers):
    from v6.seal import encode, valid

    from .custody import evidence

    for job, record in answers.items():
        path = record["file"]
        evidence(root, {"file": path, "sha256": record["evidence_sha256"]})
        receipt = read(root / path)
        expected = {
            k: v for k, v in record.items() if k not in ("file", "evidence_sha256")
        }
        require(
            receipt["job"] == job and encode(receipt["observation"]) == encode(expected)
        )
        raw = receipt["raw_sha256"]
        require(valid(raw))
        evidence(root, {"file": raw + ".raw", "sha256": raw})
    return len(answers)


def scoreboard(plan, pin, answers, receipt_root=None):
    from v6.seal import valid

    require(
        digest(plan) == pin
        and plan["budget"] == BUDGET
        and sorted(plan["events"]) == plan["items"]
    )
    config = {k: v for k, v in plan.items() if k not in ("items", "jobs", "budget")}
    locked = register(config)
    require(locked["sha256"] == pin)
    scheduled = locked["plan"]["jobs"]
    require(
        scheduled == plan["jobs"] and answers.keys() <= {r["id"] for r in scheduled}
    )
    require(all(valid(v["evidence_sha256"]) for v in answers.values()))
    require(not answers or plan["scope"] == "simulation" or receipt_root is not None)
    checked = receipts(receipt_root, answers) if receipt_root is not None else 0
    out = {}
    comparisons = []
    for track in ("fixed", "native"):
        for family in WIRES:
            rows = [r for r in scheduled if (r["track"], r["model"]) == (track, family)]
            out[track + "/" + family] = delivery(
                rows, {r["id"]: answers[r["id"]] for r in rows if r["id"] in answers}
            )
        if not answers:
            continue
        for domain in sorted({x["domain"] for x in plan["events"].values()}):
            ids = [k for k, x in plan["events"].items() if x["domain"] == domain]
            clusters = [plan["events"][k]["cluster"] for k in ids]
            for a, b in itertools.combinations(WIRES, 2):
                left = out[track + "/" + a]["first"]
                right = out[track + "/" + b]["first"]
                comparisons.append(
                    dict(
                        track=track,
                        domain=domain,
                        a=a,
                        b=b,
                        **paired([left[i] - right[i] for i in ids], clusters),
                    )
                )
    for r, padj in zip(comparisons, holm([r["p"] for r in comparisons])):
        r["holm"] = padj
    return {
        "scope": plan["scope"],
        "receipts_checked": checked,
        "plan_sha256": pin,
        "observations_sha256": digest(answers),
        "systems": out,
        "comparisons": comparisons,
        "rankable": False,
        "complete": len(answers) == len(scheduled),
        "production_authority": False,
    }


ARMS = ("rules", "engineer", "model", "assisted")


def shadow(rows, cutoff, previous):
    """Paired post-closure analysis. Missing outcomes are counted, never silently removed."""
    by = defaultdict(dict)
    ops = set()
    out = {}
    require(type(cutoff) == int and rows)
    for r in rows:
        i = r["case"]
        arm = r["arm"]
        require(arm in ARMS and arm not in by[i] and r["group"] not in previous)
        require(
            type(r["opened"]) == int
            and r["opened"] > cutoff
            and number(r["seconds"]) >= 0
        )
        require(
            all(
                type(r[k]) == str and r[k].strip()
                for k in ("case", "operator", "group")
            )
        )
        require((i, r["operator"]) not in ops)
        ops.add((i, r["operator"]))
        if r["closed"] is not None:
            require(type(r["closed"]) == int and r["closed"] > r["opened"])
            require(
                all(
                    type(r[k]) == bool
                    for k in ("correct", "critical_error", "recurrence")
                )
            )
        by[i][arm] = r
    for case in by.values():
        require(
            set(case) == set(ARMS) and len({r["group"] for r in case.values()}) == 1
        )

    def success(r):
        return (
            r["closed"] is not None
            and r["correct"]
            and not r["critical_error"]
            and not r["recurrence"]
        )

    groups = [c["rules"]["group"] for c in by.values()]
    for arm in ARMS:
        series = [c[arm] for c in by.values()]
        out[arm] = {
            "assigned": len(series),
            "lost": sum(r["closed"] is None for r in series),
            "passed": sum(success(r) for r in series),
            "critical": sum(
                r["closed"] is not None and r["critical_error"] for r in series
            ),
            "median_seconds": median(r["seconds"] for r in series),
        }
    compare = {}
    for a, b in [("assisted", "engineer"), ("model", "rules")]:
        compare[a + "-" + b] = paired(
            [success(c[a]) - success(c[b]) for c in by.values()], groups
        )
        compare[a + "-" + b]["mean_seconds_saved"] = mean(
            c[b]["seconds"] - c[a]["seconds"] for c in by.values()
        )
    return {
        "groups": len(set(groups)),
        "arms": out,
        "comparisons": compare,
        "production_authority": False,
    }


def wire_checks():
    """Offline serialization and decoding only. No HTTP request is sent."""
    from run import decode, request

    fixtures = {
        "chat": {"choices": [{"message": {"content": "A"}, "finish_reason": "stop"}]},
        "responses": {
            "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "A"}]}
            ],
            "status": "completed",
        },
        "anthropic": {
            "content": [{"type": "text", "text": "A"}],
            "stop_reason": "end_turn",
        },
        "gemini": {
            "candidates": [
                {"content": {"parts": [{"text": "A"}]}, "finishReason": "STOP"}
            ]
        },
    }
    out = {}
    for family, wire in WIRES.items():
        req = request(
            {
                "model": "offline",
                "url": "https://example.invalid/{model}",
                "wire": wire,
            },
            "probe",
            64,
            "fake",
        )
        require(b"probe" in req.data and b"64" in req.data)
        out[family] = decode(wire, fixtures[wire])[0]
    return out


def forecast(plan, offline, cutoff):
    """Seal each system's offline first-pass rates before later cases are opened."""
    require(type(cutoff) is int and offline["complete"])
    require(
        offline["plan_sha256"] == digest(plan) and offline["scope"] == plan["scope"]
    )
    if plan["scope"] != "simulation":
        require(offline["receipts_checked"] == len(plan["jobs"]))
    by_domain = defaultdict(list)
    for item, event in plan["events"].items():
        by_domain[event["domain"]].append(item)
    rates = {}
    for track in ("fixed", "native"):
        for domain, ids in by_domain.items():
            rates[track + "/" + domain] = {
                f: mean(offline["systems"][track + "/" + f]["first"][i] for i in ids)
                for f in WIRES
            }
    return {
        "cutoff": cutoff,
        "plan_sha256": digest(plan),
        "report_sha256": digest(offline),
        "scope": plan["scope"],
        "configs": {f: digest(r) for f, r in plan["models"].items()},
        "previous": sorted({x["cluster"] for x in plan["events"].values()}),
        "prior_ids": plan["items"][:],
        "rates": rates,
    }


def validate_forward(spec, pin, rows):
    """Out-of-time agreement; bounds retain cases without follow-up in the denominator."""
    require(digest(spec) == pin and rows)
    prior = {g.strip().casefold() for g in spec["previous"]}
    cases = defaultdict(dict)
    lineage = {}
    for r in rows:
        f = r["model"]
        require(f in WIRES and r["config"] == spec["configs"][f])
        require(
            all(
                type(r[k]) == str and r[k].strip()
                for k in ("group", "case", "domain", "track")
            )
        )
        i = r["case"]
        group = r["group"].strip().casefold()
        domain = r["track"] + "/" + r["domain"]
        require(
            domain in spec["rates"]
            and i not in spec["prior_ids"]
            and group not in prior
        )
        require(type(r["opened"]) is int and r["opened"] > spec["cutoff"])
        event = (group, r["domain"], r["opened"])
        require(lineage.setdefault(i, event) == event)
        require(f not in cases[domain, i])
        flags = (r["correct"], r["critical_error"], r["recurrence"])
        if r["closed"] is None:
            require(all(x is None for x in flags))
            outcome = None
        else:
            require(
                type(r["closed"]) is int
                and r["closed"] > r["opened"]
                and all(type(x) is bool for x in flags)
            )
            outcome = int(flags[0] and not flags[1] and not flags[2])
        cases[domain, i][f] = outcome

    result = {}
    for d, predicted in spec["rates"].items():
        members = {i for i, v in lineage.items() if v[1] == d.split("/", 1)[1]}
        require(members and all(set(cases[d, i]) == set(WIRES) for i in members))
        n = len(members)
        bands = {}
        for f in WIRES:
            ys = [cases[d, i][f] for i in members]
            lower = ys.count(1)
            missing = ys.count(None)
            bands[f] = {
                "predicted": predicted[f],
                "lost": missing,
                "lower": lower / n,
                "upper": (lower + missing) / n,
            }
        comparisons = Counter(
            {
                "tied_offline": 0,
                "tied_field": 0,
                "unresolved": 0,
                "concordant": 0,
                "reversed": 0,
            }
        )
        for a, b in itertools.combinations(WIRES, 2):
            if predicted[a] == predicted[b]:
                comparisons["tied_offline"] += 1
                continue
            if predicted[a] < predicted[b]:
                a, b = b, a
            if bands[a]["lower"] > bands[b]["upper"]:
                verdict = "concordant"
            elif bands[a]["upper"] < bands[b]["lower"]:
                verdict = "reversed"
            elif bands[a]["lost"] or bands[b]["lost"]:
                verdict = "unresolved"
            else:
                verdict = "tied_field"
            comparisons[verdict] += 1
        gap = None
        if not any(b["lost"] for b in bands.values()):
            gap = mean(abs(b["predicted"] - b["lower"]) for b in bands.values())
        result[d] = dict(
            comparisons,
            cases=n,
            groups=len({lineage[i][0] for i in members}),
            systems=bands,
            mean_absolute_gap=gap,
        )
    return {
        "domains": result,
        "scope": spec["scope"],
        "rows_sha256": digest(rows),
        "forecast_sha256": pin,
        "rankable": False,
        "production_authority": False,
    }

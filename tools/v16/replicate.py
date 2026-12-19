"""Offline future multi-vendor incident trial. Does not dispatch or rescore the v16 pilot.

Use a trusted outer plan pin recorded before inference and a run pin recorded
before opening outcomes. The signer/clock and payment evidence need external
custody. Only synthetic unit tests are distributed for this protocol.
"""

import argparse
import json
import math
import random
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from statistics import mean

from v6.seal import private, unique, valid
from v11.core import bounded, encode, output, require, sha

from v16.field import screening
from v16.field_control import Lineage, exact, integer

VENDORS = ("OpenAI", "Anthropic", "Google", "DeepSeek", "GLM", "Kimi")
BUDGET = {"extra_spend": 0, "tokens": 64000, "seconds": 240, "tools": 0, "turns": 1}
SCALE = 1_000_000


def schedule(plan):
    """Seeded Latin rotation. Each active config appears once per complete round."""
    active = [i for i, w in enumerate(plan["slots"]) if w["config"] is not None]
    require(integer(plan["rounds"]) >= 3)
    random.Random(integer(plan["seed"])).shuffle(active)
    return [
        (r, active[(i + r) % len(active)])
        for r in range(plan["rounds"])
        for i in range(len(active))
    ]


def sign_p(w, l):
    """Two-sided exact sign test, conditioning on the number of nonzero component differences."""
    n = w + l
    if w == l:
        return 1.0
    # Compute the binomial coefficients once, avoiding repeated factorials.
    t = total = 1
    for i in range(min(w, l)):
        t = t * (n - i) // (i + 1)
        total += t
    return min(1.0, max(math.ulp(0.0), 2 * total / (1 << n)))


def power(n, family, alt):
    """Conditional rejection probability at the first Holm gate, under independent signs."""
    require(
        type(n) is int
        and n >= 0
        and type(family) is int
        and family > 0
        and bounded(alt, 0.5000001, 0.9999999)
    )
    threshold = 1 << n
    t = 1
    tail = 0
    parts = []
    for k in range((n + 1) // 2):
        tail += t
        if 40 * family * tail > threshold:
            break
        for count in (k, n - k):
            parts.append(
                math.exp(
                    math.log(t) + count * math.log(alt) + (n - count) * math.log1p(-alt)
                )
            )
        t = t * (n - k) // (k + 1)
    return min(1.0, math.fsum(parts))


def adjust(values):
    """Preserve all planned contrasts in Holm's family, including unavailable slots."""
    result = [None] * len(values)
    last = 0.0
    for i, (p, k) in enumerate(
        sorted((p, k) for k, p in enumerate(values) if p is not None)
    ):
        last = min(1.0, max(last, (len(values) - i) * p))
        result[k] = last
    return result


def lineage(plan):
    rows = plan["events"]
    blocked = plan["blocked"]
    require(
        type(rows) is list
        and rows
        and type(blocked) is list
        and all(valid(h) for h in blocked)
    )
    excluded = set(blocked)
    require(len(excluded) == len(blocked))
    present = set()
    graph = Lineage()
    parents = []
    for row in rows:
        exact(row, "parent sources input")
        p = row["parent"]
        item = row["input"]
        src = row["sources"]
        require(
            valid(p)
            and valid(item)
            and item not in present
            and type(src) is list
            and src
            and all(valid(k) for k in src)
            and len(set(src)) == len(src)
        )
        require(excluded.isdisjoint([p, item, *src]))
        present.add(item)
        parents.append(p)
        for k in src:
            graph.join(p, "source", k)
    # The parent namespace and shared-exposure namespace never silently alias.
    sources = {k for row in rows for k in row["sources"]}
    require(
        set(parents).isdisjoint(sources) and present.isdisjoint(sources | set(parents))
    )
    return parents, [graph.group(p) for p in parents]


def check_plan(plan, labels):
    exact(
        plan,
        "version frozen budget rounds seed contract scorer alpha win_assumption endpoint labels_pin blocked slots events",
    )
    require(
        plan["version"] == "replicate-events-v1"
        and plan["endpoint"] == "cluster-brier"
        and plan["alpha"] == 0.05
    )
    require(
        encode(plan["budget"]) == encode(BUDGET)
        and bounded(plan["win_assumption"], 0.5000001, 0.9999999)
    )
    require(
        valid(plan["contract"]) and valid(plan["scorer"]) and valid(plan["labels_pin"])
    )
    exact(labels, "nonce y opened")
    require(
        valid(labels["nonce"])
        and type(labels["y"]) is list
        and len(labels["y"]) == len(plan["events"])
        and all(type(y) is int and y in (0, 1) for y in labels["y"])
    )
    require(integer(plan["frozen"]) < integer(labels["opened"]))
    slots = plan["slots"]
    require(type(slots) is list and {r["vendor"] for r in slots} == set(VENDORS))
    configs = set()
    counts = Counter(s["vendor"] for s in slots)
    for s in slots:
        exact(s, "vendor config absence")
        k = s["config"]
        if k is None:
            require(
                s["absence"] in ("quota", "route", "unavailable", "not-authorized")
                and counts[s["vendor"]] == 1
            )
        else:
            require(s["absence"] is None and valid(k) and k not in configs)
            configs.add(k)
    return lineage(plan)


def check_records(plan, pin, run, opened):
    exact(run, "plan sealed stopped runs")
    require(
        run["plan"] == pin
        and type(run["stopped"]) is bool
        and type(run["runs"]) is list
    )
    frozen = plan["frozen"]
    require(frozen < integer(run["sealed"]) < opened)
    order = schedule(plan)
    require(
        len(run["runs"]) <= len(order)
        and (run["stopped"] or len(run["runs"]) == len(order))
    )
    seen = set()
    grouped = defaultdict(list)
    calls = 0
    last = frozen
    for record, (k, i) in zip(run["runs"], order, strict=False):
        require(integer(record["round"]) == k and integer(record["slot"]) == i)
        status = record["status"]
        grouped[i].append(record)
        if status in ("quota", "missing", "unavailable"):
            exact(record, "round slot status")
            continue
        exact(
            record,
            "round slot config plan contract scorer budget session receipt started elapsed_ms included credits extra_spend fresh tokens status source ppm",
        )
        require(status in ("ok", "invalid", "timeout", "aborted", "over_budget"))
        require(
            record["plan"] == pin
            and record["config"] == plan["slots"][i]["config"]
            and all(
                encode(record[key]) == encode(plan[key])
                for key in ("contract", "scorer", "budget")
            )
        )
        require(
            record["fresh"] is True
            and record["included"] is True
            and record["credits"] is False
            and integer(record["extra_spend"]) == 0
        )
        started = integer(record["started"])
        elapsed = integer(record["elapsed_ms"])
        tokens = integer(record["tokens"])
        require(
            elapsed > 0
            and frozen < started
            and last <= started
            and started * 1000 + elapsed <= run["sealed"] * 1000
        )
        last = started
        calls += 1
        for h in (record["session"], record["receipt"]):
            require(valid(h) and h not in seen)
            seen.add(h)
        if record["source"] is not None:
            h = record["source"]
            require(valid(h) and h not in seen)
            seen.add(h)
        over = tokens > BUDGET["tokens"] or elapsed > BUDGET["seconds"] * 1000
        require(over == (status == "over_budget"))
        if status == "ok":
            require(tokens > 0 and record["source"] is not None)
            v = record["ppm"]
            require(
                type(v) is list
                and len(v) == len(plan["events"])
                and all(integer(q) <= SCALE for q in v)
            )
        else:
            require(record["ppm"] is None)
    if any(z["status"] == "aborted" for z in run["runs"]):
        require(
            run["stopped"]
            and run["runs"][-1]["status"] == "aborted"
            and all(z["status"] != "aborted" for z in run["runs"][:-1])
        )
    return grouped, calls


def cluster_loss(pred, y, parents, groups):
    """Average the rows of each parent, then the linked parents of each component."""
    p = defaultdict(list)
    by_component = defaultdict(set)
    for v, t, parent, g in zip(pred, y, parents, groups, strict=True):
        p[parent].append((v - SCALE * t) ** 2)
        by_component[g].add(parent)
    by_parent = {k: Fraction(sum(v), len(v) * SCALE**2) for k, v in p.items()}
    return {g: mean(by_parent[a] for a in ids) for g, ids in by_component.items()}


def measure(records, plan, y, parents, groups):
    series = []
    for row in records:
        if row["status"] == "ok":
            series.append(cluster_loss(row["ppm"], y, parents, groups))
    if len(series) != plan["rounds"]:
        return None, None
    vector = {g: mean(z[g] for z in series) for g in series[0]}
    means = [float(mean(z.values())) for z in series]
    # Secondary 5% budget is pooled per session, not a competition of the best seed.
    supplementary = [
        screening(list(zip(row["ppm"], y, strict=True))) for row in records
    ]
    summary = {
        "cluster_brier": float(mean(vector.values())),
        "rounds": means,
        "range": [min(means), max(means)],
        "row_ap": [z["ap"] for z in supplementary],
        "row_review_5pct": [z["review_percent"]["5"] for z in supplementary],
    }
    return summary, vector


def analyze(plan, pin, run, labels):
    parents, groups = check_plan(plan, labels)
    records, calls = check_records(plan, pin, run, labels["opened"])
    slots = []
    vectors = {}
    for i, c in enumerate(plan["slots"]):
        summary, v = measure(records[i], plan, labels["y"], parents, groups)
        if v is not None:
            vectors[i] = v
        slots.append(
            {
                "slot": i,
                "vendor": c["vendor"],
                "config": c["config"],
                "absence": c["absence"],
                "status": [q["status"] for q in records[i]],
                "score": summary,
            }
        )
    comparisons = []
    correction = []
    for i, j in combinations(range(len(slots)), 2):
        same = slots[i]["vendor"] == slots[j]["vendor"]
        row = {
            "pair": [i, j],
            "same_vendor": same,
            "nonzero": None,
            "delta": None,
            "p": None,
            "holm": None,
            "conditional_power": None,
            "result": "missing",
        }
        comparisons.append(row)
        if not same:
            correction.append(row)
        if run["stopped"]:
            row["result"] = "aborted"
            continue
        if i not in vectors or j not in vectors:
            continue
        diff = [v - vectors[j][k] for k, v in vectors[i].items()]
        wins = sum(d < 0 for d in diff)
        losses = sum(d > 0 for d in diff)
        row.update(
            delta=float(mean(diff)),
            nonzero=wins + losses,
            wins_left=wins,
            wins_right=losses,
            result="within_vendor" if same else "paired",
        )
        if not same:
            row["p"] = sign_p(wins, losses)
    cache = {}
    for row, h in zip(correction, adjust([z["p"] for z in correction]), strict=True):
        row["holm"] = h
        if h is not None:
            n = row["nonzero"]
            if n not in cache:
                cache[n] = power(n, len(correction), plan["win_assumption"])
            row["conditional_power"] = cache[n]
    return {
        "endpoint": plan["endpoint"],
        "calls": calls,
        "rows": len(parents),
        "parents": len(set(parents)),
        "components": len(set(groups)),
        "rounds": plan["rounds"],
        "slots": slots,
        "contrasts": comparisons,
        "cross_vendor": any(z["p"] is not None for z in correction),
        "complete": not run["stopped"] and len(vectors) == len(slots),
        "aborted": run["stopped"],
        "holm_family": len(correction),
        "win_assumption": plan["win_assumption"],
        "positive_rows": sum(labels["y"]),
        "positive_parents": len(
            {k for k, y in zip(parents, labels["y"], strict=True) if y}
        ),
        "positive_components": len(
            {k for k, y in zip(groups, labels["y"], strict=True) if y}
        ),
        "requested_vendors": len(
            {s["vendor"] for s in slots if s["config"] is not None}
        ),
        "complete_vendors": len({s["vendor"] for s in slots if s["score"] is not None}),
        "first_holm_gate": 0.05 / len(correction),
        "min_nonzero_to_reach_first_gate": math.ceil(math.log2(40 * len(correction))),
        "enterprise": "pending",
        "rankable": False,
        "billing_verified": False,
        "independence_verified": False,
    }


def audit(directory, plan_pin, run_pin):
    root = private(directory)

    def checked(name, pin):
        path = (root / name).resolve(strict=True)
        require(path.is_relative_to(root) and path.is_file() and valid(pin))
        raw = path.read_bytes()
        require(sha(raw) == pin)
        return json.loads(raw, object_pairs_hook=unique)

    plan = checked("plan.json", plan_pin)
    run = checked("run.json", run_pin)
    labels = checked("labels.json", plan["labels_pin"])
    return analyze(plan, plan_pin, run, labels) | {
        "plan_sha256": plan_pin,
        "run_sha256": run_pin,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for k in ("directory", "plan_pin", "run_pin"):
        cli.add_argument(k)
    try:
        output(audit(**vars(cli.parse_args())))
    except (ValueError, OSError, KeyError, TypeError, OverflowError):
        raise SystemExit(
            "Ineligible or incomplete replication evidence; no score."
        ) from None

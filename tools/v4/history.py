"""Offline construct-validity checks against frozen v0.1–v0.3 artifacts.

The controls intentionally know the legacy generator, never the model's internal
process. A high shortcut score is a property of the test, not proof of misconduct.
"""

import argparse
import ast
import hashlib
import json
import math
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from silicon import tasks as quantitative_tasks


def read(file):
    return json.loads((ROOT / file).read_text(encoding="utf-8"))


def lines(file):
    return list(map(json.loads, (ROOT / file).read_text(encoding="utf-8").splitlines()))


def options(prompt):
    numbers = [float(x) for x in re.findall(r" [ABCD]\)(\S+)", prompt)]
    if (
        len(numbers) != 4
        or len(set(numbers)) != 4
        or not all(map(math.isfinite, numbers))
    ):
        raise ValueError("not a four-option legacy item")
    return numbers


def option_candidates(numbers):
    """Consider only the four displayed numbers. No ID, stem, RNG or answer key."""

    def possible(x):
        if x == 0:
            return False
        if x == round(x):
            step = max(1, round(abs(x) / 10))
            legal = {
                x + i * step
                for i in (-3, -2, -1, 1, 2, 3, 4)
                if x + i * step > 0 or x < 0
            }
            return all(y in legal for y in numbers if y != x)
        scale = (0.5, 0.75, 0.85, 0.9, 0.95, 1.05, 1.1, 1.2, 1.5, 2)
        return all(
            any(math.isclose(y, x * z, rel_tol=1e-5) for z in scale)
            for y in numbers
            if y != x
        )

    return [letter for letter, x in zip("ABCD", numbers) if possible(x)]


def id_only(tag):
    # Historical generator placed the correct value in slot 0 before permutation.
    order = list(range(4))
    random.Random("order-" + tag).shuffle(order)
    return "ABCD"[order.index(0)]


def audit_options(rows):
    plausible = [option_candidates(options(t["prompt"])) for t in rows]
    keys = [t["gold"] for t in rows]
    pairs = {}
    for t in rows:
        if t["pair"]:
            pairs.setdefault(t["pair"], []).append(t["value"])
    if any(len(p) != 2 or p[0] != p[1] for p in pairs.values()):
        raise ValueError("bilingual pairing drift")
    return {
        "n": len(rows),
        "distinct_prompts": len({x["prompt"] for x in rows}),
        "families": len({x["family"] for x in rows}),
        "language_pairs": len(pairs),
        "keys": dict(sorted(Counter(keys).items())),
        "id_only_pass": sum(id_only(t["id"]) == t["gold"] for t in rows),
        "options_only_single": len([v for v in plausible if len(v) == 1]),
        "options_only_single_pass": sum(v == [k] for v, k in zip(plausible, keys)),
        "options_only_first_or_A_pass": sum(
            (v or ["A"])[0] == k for v, k in zip(plausible, keys)
        ),
    }


def k_parts(prompt):
    prefix, choices = prompt.split(": ", 1)
    items, rest = choices.split("? ", 1)
    options = items.replace(", or ", ", ").split(", ")
    if len(set(options)) != 4:
        raise ValueError("unsupported K format")
    return prefix, options, rest.split("\n[case_nonce:")[0]


def knowledge():
    return [x for x in lines("data/dram72.jsonl") if x["capability"] == "K"]


def k_challenge(seed):
    """Four balanced public forms. Each item has each answer position exactly once.

    Returns (public forms, local evaluation metadata). Keep sessions separate.
    The seed varies order only. Content is public and must never be called sealed.
    """
    rows = knowledge()

    def key(part):
        return hashlib.sha256(f"dram-k4/{seed}/{part}".encode()).hexdigest()

    by_start = sorted(rows, key=lambda t: key("start/" + t["id"]))
    forms, grading = [[] for _ in range(4)], {}
    for i, t in enumerate(by_start):
        prefix, choices, tail = k_parts(t["prompt"])
        decoys = [c for c in choices if c != t["gold"]]
        if len(decoys) != 3:
            raise ValueError("expected one key")
        for p, form in enumerate(forms):
            tag = key(f"case/{p}/" + t["id"])[:24]
            order = sorted(decoys, key=lambda c: key(tag + "/" + c))
            order.insert((i + p) % 4, t["gold"])
            msg = (
                prefix + ": " + ", ".join(order[:3]) + ", or " + order[-1] + "? " + tail
            )
            form.append({"id": tag, "prompt": msg})
            grading[tag] = (t["id"], t["gold"])
    return [sorted(f, key=lambda x: x["id"]) for f in forms], grading


def k_score(seed, answers):
    forms, grading = k_challenge(seed)
    if not isinstance(answers, dict) or set(answers) - set(grading):
        raise ValueError("unexpected answer id or format")
    totals = Counter()
    passed = []
    for form in forms:
        count = 0
        for row in form:
            case_id, gold = grading[row["id"]]
            obj = answers.get(row["id"])
            guess = (
                obj.get("answer")
                if isinstance(obj, dict) and set(obj) == {"answer"}
                else None
            )
            hit = (
                isinstance(guess, str)
                and " ".join(guess.lower().split()) == gold.lower()
            )
            totals[case_id] += int(hit)
            count += int(hit)
        passed.append(count)
    return {
        "questions": len(totals),
        "forms": len(forms),
        "missing": len(grading) - len(answers),
        "correct_by_form": passed,
        "all_positions_correct": sum(v == len(forms) for v in totals.values()),
    }


def audit_dpb():
    rows = lines("data/dram72.jsonl")
    forms, _ = k_challenge(0)
    first = {t["id"]: {"answer": k_parts(t["prompt"])[1][0]} for f in forms for t in f}
    diag = [t for t in rows if t["capability"] == "D"]
    cause = [
        ast.literal_eval(t["prompt"].split("Cause options: ")[1].splitlines()[0])
        for t in diag
    ]
    uncertain = "insufficient evidence for any listed cause"
    return {
        "n": len(rows),
        "cells": len({(t["group"], t["capability"]) for t in rows}),
        "critical": sum(t["critical"] for t in rows),
        "counts": dict(sorted(Counter(t["capability"] for t in rows).items())),
        "K_first_pass": sum(
            k_parts(t["prompt"])[1][0] == t["gold"] for t in knowledge()
        ),
        "K_first_control": k_score(0, first),
        "G_zero_violations": sum(
            t["gold"] == [] for t in rows if t["capability"] == "G"
        ),
        "D_insufficient_offered": sum(uncertain in x.values() for x in cause),
        "D_insufficient_expected": sum(
            x[t["gold"]["cause_id"]] == uncertain for t, x in zip(diag, cause)
        ),
        "E_mapping": sum(
            t["check"]["kind"] == "mapping" for t in rows if t["capability"] == "E"
        ),
        "X_gold_sizes": sorted(
            {len(t["gold"]) for t in rows if t["capability"] == "X"}
        ),
    }


def audit_engineering():
    result = read("results/v3/max.json")
    items = result["items"]
    cases = {}
    for name in sorted({x["suite"] for x in items}):
        sub = [x for x in items if x["suite"] == name]
        cases[name] = {
            "n": len(sub),
            "passed": sum(t["passed"] for t in sub),
            "clusters": len({t["cluster"] for t in sub}),
        }
    old = read("data/v2/repairs.json")
    new = read("data/v3/swe.json")
    swe_tests = [x["detail"]["test"] for x in items if x["suite"] == "swe"]
    fab = [x for x in items if x["suite"] == "fab"]
    crit = {}
    for period in ("A", "B"):
        crit[period] = {
            (x["id"], r["id"])
            for x in fab
            for r in x["detail"][period]["lots"]
            if r["critical"]
        }
    return {
        "suites": cases,
        "recorded_clusters": len({(t["suite"], t["cluster"]) for t in items}),
        "full_final_suites": sum(s["n"] == s["passed"] for s in cases.values()),
        "sessions": result["sessions"],
        "swe_reused_repo_cases": sum(
            x["repo"] in {t["repo"] for t in old} for x in new
        ),
        "swe_reused_task_ids": len({t["id"] for t in old} & {t["id"] for t in new}),
        "swe_tests": {
            k: sum(t[k] for t in swe_tests)
            for k in ("f2p", "p2p", "expected_f2p", "expected_p2p")
        },
        "fab_critical_lots": {k: len(v) for k, v in crit.items()},
        "fab_critical_episodes": {k: len({x[0] for x in v}) for k, v in crit.items()},
        "fab_critical_lots_both": len(crit["A"] & crit["B"]),
        "fab_critical_lots_union": len(crit["A"] | crit["B"]),
    }


def audit():
    v1 = read("results/local.json")["runs"]
    previous = [(r["suite"], t["id"]) for r in v1 for t in r["items"]]
    v2 = read("results/v2/max.json")
    groups = {s["suite"] for s in v2["scores"]}
    recorded = {k: read(f"results/v2/{k}.json")["items"] for k in sorted(groups)}
    current = {(k, t["id"]) for k, items in recorded.items() for t in items}
    if len(current) != v2["total_answers"]:
        raise ValueError("inconsistent panel size")
    full = quantitative_tasks()
    paper = [
        x
        for file in sorted((ROOT / "data/v2/questions").glob("S*.jsonl"))
        for x in lines(file)
    ]
    if paper != [{"id": x["id"], "prompt": x["prompt"]} for x in full]:
        raise ValueError("legacy generator and archived material differ")
    sample = [x for x in full if ("semi320", x["id"]) in current]
    observed = {x["id"] for x in sample}
    unseen = [x for x in full if x["id"] not in observed]
    seen_families = {x["family"] for x in sample}
    return {
        "v1": {
            "recorded": len(previous),
            "unique_suite_ids": len(set(previous)),
            "common_with_v2": len(set(previous) & current),
        },
        "dpb": audit_dpb(),
        "v2": {
            "n": len(current),
            "passed": sum(
                t["state"] == "pass" for row in recorded.values() for t in row
            ),
            "per_suite": {
                k: {
                    "n": len(row),
                    "passed": sum(x["state"] == "pass" for x in row),
                    "families": len({x["family"] for x in row}),
                }
                for k, row in recorded.items()
            },
            "quantitative_sample": audit_options(sample),
            "quantitative_bank": audit_options(full),
            "unsampled": len(unseen),
            "unsampled_seen_family": sum(x["family"] in seen_families for x in unseen),
            "semi_and_layout_n": len(sample) + len(recorded["layout158"]),
        },
        "v3": audit_engineering(),
    }


def unique_object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--k-form", type=int, choices=range(1, 5))
    modes.add_argument("--k-score", type=Path)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.k_form:
        result = k_challenge(args.seed)[0][args.k_form - 1]
    elif args.k_score:
        answers = json.loads(
            args.k_score.read_text(encoding="utf-8"), object_pairs_hook=unique_object
        )
        result = k_score(args.seed, answers)
    else:
        result = audit()
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))

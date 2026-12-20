"""First-answer scoring. Whole papers, item-level coverage and conditional matched sets are separate."""

from collections import Counter, defaultdict
from itertools import combinations

from v4 import quant
from v19 import entry
from v19.score import bundles
from v20 import boundary, runner
from v20.source import ROOT, load, need, seal

from .evidence import template, verify_row
from .plan import DATA, SLOTS, split


def ticks(answers):
    g = load(ROOT / "data/v20/boundaries.json")
    ids = set(g["labels"])
    need(answers.keys() <= ids)
    # Reuse the exact v20 verifier on submitted IDs. No credit for missing items.
    sub = dict(g, labels={k: v for k, v in g["labels"].items() if k in answers})
    result = boundary.grade(answers, g["pin"], sub)
    correct = {k for k, v in answers.items() if v == g["labels"][k]}
    c = result["counts"]
    missing = ids - answers.keys()
    family = {}
    for name in sorted(set(g["devices"].values())):
        group = {k for k in ids if g["devices"][k] == name}
        family[name] = [len(group & correct), len(group - missing), len(group)]
    never = {k for k, v in g["labels"].items() if v == -1}
    return (
        {
            "exact": len(correct),
            "n": len(ids),
            "submitted": len(answers),
            "missing": len(missing),
            "counts": c,
            "never": [len(never & correct), len(never)],
            "reachable": [len(correct - never), len(ids - never)],
            "false_allow": c.get("early", 0) + c.get("spurious_window", 0),
            "family": family,
            "complete_paper": not missing,
        },
        set(answers),
        correct,
    )


def specialist(lane, answers):
    test = split(lane)
    q = entry.packet(lane, test)
    stats = entry.evaluate(lane, answers, q["pin"], test)
    bank = entry.selection(lane, test)
    if lane == "foundation":
        good = {
            k
            for k, r in bank.items()
            if quant.check(r, answers.get(k)) == "pass"
            and (r["unit"] not in quant.EXACT or type(answers[k]["value"]) == int)
        }
        need(stats["zh_pass"] + stats["en_pass"] == len(good))
        return (
            {
                "n": len(bank),
                "submitted": len(answers),
                "exact": len(good),
                "original": stats,
            },
            set(answers),
            good,
        )
    m = stats["metrics"]
    counts = {
        k: sum(a[k] for a in m.values())
        for k in (
            "items",
            "primary",
            "invalid",
            "exact",
            "pairs",
            "complete",
            "wrong_release",
            "negative",
            "declared_pass",
            "opposite_pass",
            "stable_pass",
        )
    }
    pair_ok = set()
    pair_valid = set()
    valid = set()
    for a, b in bundles(bank):
        ids = (a["id"], b["id"])
        ys = (a["y"], b["y"])
        for k, y in zip(ids, ys):
            v = answers.get(k)
            if (
                type(v) == list
                and len(v) == len(y)
                and type(v[0]) == bool
                and all(type(x) == int for x in v[1:])
            ):
                valid.add(k)
        if valid.issuperset(ids):
            pair_valid.add(a["pair"])
            if all(answers[k] == y for k, y in zip(ids, ys)):
                pair_ok.add(a["pair"])
    need(
        len(pair_ok) == counts["complete"]
        and len(valid) + counts["invalid"] == len(bank)
    )
    return (
        dict(
            counts,
            n=len(bank),
            submitted=len(answers),
            valid_pairs=len(pair_valid),
            by_kind=m,
        ),
        pair_valid,
        pair_ok,
    )


def compare(studies, unit):
    shared = set.intersection(*(x[1] for x in studies.values()))
    models = {s: len(shared & x[2]) if shared else None for s, x in studies.items()}
    discordance = {}
    for a, b in combinations(SLOTS, 2):
        left = studies[a][2] & shared
        right = studies[b][2] & shared
        discordance[a + "/" + b] = {
            "left_only": len(left - right),
            "right_only": len(right - left),
            "both": len(left & right),
            "neither": len(shared - (left | right)),
        }
    return {
        "n": len(shared),
        "unit": unit,
        "ids": seal(sorted(shared)),
        "passed": models,
        "discordance": discordance,
    }


def paper(rows):
    idx = load(DATA / "index.json")
    keys = [(x["mode"], x["slot"], x["job"]) for x in rows]
    need(keys == list(template()), "missing or reordered attempts")
    active = [x for x in rows if x["response"] is not None]
    need(len({x["response"] for x in active}) == len(active), "duplicated response")
    need(len(active) == len(rows) or any(x["status"] == "unaccepted" for x in rows))
    answers = defaultdict(dict)
    reports = defaultdict(list)
    items = defaultdict(set)
    for row in rows:
        job = row["job"]
        key = (
            row["mode"],
            job if job.endswith("-all") else job.split("-")[0],
            row["slot"],
        )
        ids = idx[job]
        need(ids and len(set(ids)) == len(ids) and not items[key].intersection(ids))
        items[key].update(ids)
        a = verify_row(row, ids)
        answers[key].update(a)
        reports[key].append((row, len(a) == len(ids)))
    summary = {}
    for mode, lane in sorted({(m, k) for m, k, _ in items}):
        studies = {}
        matched = {}
        for s in SLOTS:
            key = mode, lane, s
            a = answers[key]
            if lane in ("first-all", "first"):
                study = ticks(a)
                unit = "group"
                need(
                    items[key] == set(load(ROOT / "data/v20/boundaries.json")["labels"])
                )
            elif lane == "trace-all":
                q, gold = runner.timing()
                need(items[key] == set(gold))
                result = runner.trace_grade(a, q["pin"]) if a else None
                study = (
                    {
                        "n": 100,
                        "submitted": len(a),
                        "exact": result["matched"] if result else None,
                        "original": result,
                    },
                    set(a),
                    {k for k in a if a[k] == gold[k]},
                )
                unit = "trace"
            else:
                need(
                    items[key]
                    == {x["id"] for x in entry.packet(lane, split(lane))["cases"]}
                )
                study = specialist(lane, a)
                unit = "item" if lane == "foundation" else "pair"
            rs = reports[key]
            deferred = {
                k
                for r, v in rs
                if r["status"] in ("unaccepted", "unsent")
                for k in idx[r["job"]]
            }
            infrastructure = {
                k
                for r, v in rs
                if r["status"] in ("transport", "invalid_session")
                for k in idx[r["job"]]
            }
            excluded = deferred | infrastructure
            eligible = items[key] - excluded
            study[0]["unadmitted_items"] = len(deferred)
            study[0]["infrastructure_items"] = len(infrastructure)
            study[0]["evaluable_items"] = len(eligible)
            if lane in ("engineering", "theory"):
                paired = bundles(entry.selection(lane, split(lane)))
                study[0]["unadmitted_pairs"] = sum(
                    any(row["id"] in deferred for row in pair) for pair in paired
                )
                study[0]["admitted_pairs"] = len(paired) - study[0]["unadmitted_pairs"]
                eligible = {
                    pair[0]["pair"]
                    for pair in paired
                    if not any(r["id"] in excluded for r in pair)
                }
                study[0]["evaluable_pairs"] = len(eligible)
            if not eligible:
                study = (
                    {
                        k: v
                        for k, v in study[0].items()
                        if k
                        in (
                            "n",
                            "pairs",
                            "submitted",
                            "unadmitted_items",
                            "infrastructure_items",
                            "evaluable_items",
                            "unadmitted_pairs",
                            "admitted_pairs",
                            "evaluable_pairs",
                        )
                    }
                    | {"exact": None, "complete": None},
                    set(),
                    set(),
                )
            matched[s] = (None, eligible, study[2])
            study[0]["packets"] = {
                "n": len(rs),
                "complete": sum(v for r, v in rs),
                "rejected_requests": sum(len(r.get("rejected", [])) for r, v in rs),
                "status": dict(Counter(r["status"] for r, v in rs)),
                "known_tokens": sum(r["tokens"] or 0 for r, v in rs),
                "unmetered": sum(
                    r["tokens"] is None and r["response"] is not None for r, v in rs
                ),
            }
            if lane == "first-all" and not a:
                study[0]["exact"] = None
            if lane == "engineering":
                dv = {
                    r["id"]
                    for r in entry.selection(lane, split(lane))
                    if r["x"]["kind"] == "dv"
                }
                study[0]["packet_mix"] = {
                    label: dict(
                        Counter(
                            r["status"]
                            for r, _ in rs
                            if bool(dv.intersection(idx[r["job"]])) == flag
                        )
                    )
                    for flag, label in [(True, "includes_dv"), (False, "without_dv")]
                }
            studies[s] = study
        report = {
            "models": {s: x[0] for s, x in studies.items()},
            "common": compare(studies, unit),
            "delivery": compare(matched, unit),
        }
        if lane.startswith("first"):
            same = set.intersection(*(v[1] for v in studies.values()))
            report["equal_predictions_on_common"] = {
                a
                + "/"
                + b: sum(
                    answers[mode, lane, a][k] == answers[mode, lane, b][k] for k in same
                )
                for a, b in combinations(SLOTS, 2)
            }
        summary.setdefault(mode, {})[lane] = report
    return summary

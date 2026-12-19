"""Recheck public controls and grade engineering-only diagnostics; no model or enterprise I/O."""

import random
import sys
from collections import defaultdict
from pathlib import Path

from v6.seal import valid
from v7 import external
from v11.core import encode, output, read, require, sha

from v16 import eng_lite, eng_rtl, eng_state, eng_timing

PATH = Path("results/v16/engineering.json")
TRACKS = ("ddr", "chain", "bank", "state")


def suites(seed=16017):
    """Retain only public stimuli in packet(), no rule IDs, stage names or order hints."""
    ddr = []
    for r in eng_timing.bank_contrasts():
        x = {k: r[k] for k in ("speed", "width", "prefix", "query", "ticks")}
        y = [
            not eng_timing.timing_gate(
                r["speed"], r["width"], r["prefix"], [t, *r["query"]]
            )
            for t in r["ticks"]
        ]
        require(y == r["expected"])
        ddr.append((x, y))
    # Submitted true = safe. For a fixed local FSM, issue is preempted when a
    # refresh arrives before the column threshold and at least 11 clocks of blockage.
    bank = []
    for _, a, c, d, f, w in eng_rtl.bank_rows():
        bank.append(
            ({"a": a, "c": c, "d": d, "f": f, "w": w}, [not (c - a >= 11 and d < c)])
        )
    rows = {}
    for k, items in zip(
        TRACKS, (ddr, eng_timing.chain(), bank, list(eng_state.cases())), strict=True
    ):
        require(len({encode(x) for x, y in items}) == len(items))
        v = [(x, y, i // 2) for i, (x, y) in enumerate(items)]
        # Separate RNG streams also avoid coupling presentation order across tracks.
        random.Random(str(seed) + "/" + k).shuffle(v)
        rows[k] = v
    return rows


def packet(rows):
    return {k: [x for x, _, _ in group] for k, group in rows.items()}


def score(rows, pred):
    require(type(pred) == dict and set(pred) == set(rows) == set(TRACKS))
    scores = {}
    for key, group in rows.items():
        guesses = pred[key]
        require(type(guesses) == list and len(guesses) == len(group))
        hits = defaultdict(list)
        points = ok = unsafe = false_hold = adverse = 0
        for (_, y, j), p in zip(group, guesses, strict=True):
            require(
                type(p) == list and len(p) == len(y) and all(type(t) == bool for t in p)
            )
            hits[j].append(p == y)
            points += len(p)
            for a, b in zip(p, y, strict=True):
                ok += int(a == b)
                adverse += int(not b)
                unsafe += int(a and not b)
                false_hold += int(b and not a)
        require(all(len(v) == 2 for v in hits.values()))
        scores[key] = {
            "pairs": len(hits),
            "passed_pairs": sum(all(v) for v in hits.values()),
            "correct_points": ok,
            "points": points,
            "adverse_points": adverse,
            "unsafe": unsafe,
            "false_hold": false_hold,
        }
    return scores


def shortcut(x):
    a = min(x["ticks"])
    delta = a - x["prefix"][0][0]
    if delta in (100, 102):
        return [False] * 3
    if delta == 300:
        return [True] * 3
    return [t != a for t in x["ticks"]]


def controls(rows):
    public, labels = external.command_cases()
    old = external.command_grade(labels, {k: shortcut(v) for k, v in public.items()})
    weak = {
        "ddr": [shortcut(x) for x, _, _ in rows["ddr"]],
        "chain": [[False, True, True] for _ in rows["chain"]],
        "bank": [[x["c"] - x["a"] < 11] for x, _, _ in rows["bank"]],
        "state": [[False] for _ in rows["state"]],
    }
    probes = {
        "shortcut": weak,
        "pass": {k: [[True] * len(y) for _, y, _ in g] for k, g in rows.items()},
        "hold": {k: [[False] * len(y) for _, y, _ in g] for k, g in rows.items()},
        "reference": {k: [y for _, y, _ in g] for k, g in rows.items()},
    }
    return {
        "legacy_x16": old,
        "packet_sha256": sha(encode(packet(rows))),
        "new": {k: score(rows, p) for k, p in probes.items()},
    }


def policy():
    return {
        "release_authority": False,
        "jedec_clause_coverage": None,
        "device_failures": 0,
        "engineering_diagnostic_only": True,
        "ranking_weight": 0,
        "precharge_model_relations": [
            "PREpb-PREpb nPPD",
            "PREpb-PREab nPPD",
            "REFab-PREab nRFC",
        ],
        "witness": "DDR5 parameters from X08 and pinned device, HBM3/4 from model only. JEDEC applicability pending.",
    }


def verify(result=None):
    obj = read(PATH) if result is None else result
    require(set(obj) == {"policy", "lite", "rtl", "timing", "state", "controls"})
    require(encode(obj["policy"]) == encode(policy()))
    rows = suites()
    comp = controls(rows)
    require(encode(comp) == encode(obj["controls"]))
    require(comp["legacy_x16"]["passed"] == 128)
    for name, t in comp["new"]["reference"].items():
        require(
            t["pairs"] == t["passed_pairs"] and not t["unsafe"] and not t["false_hold"]
        )
        require(comp["new"]["shortcut"][name]["passed_pairs"] < t["pairs"])
        require(
            comp["new"]["hold"][name]["false_hold"] > 0
            and comp["new"]["pass"][name]["unsafe"] > 0
        )
    gaps = eng_timing.gaps()
    require(
        len(gaps) == 12
        and all(
            t["old"] == [True] * 3 and t["strict"] == [False, True, True] for t in gaps
        )
    )
    require(
        obj["timing"]
        == {
            "refs": read("results/v15/timing.json")["sources"],
            "X16": sha(encode([r["expected"] for r in eng_timing.bank_contrasts()])),
            "additional": ["011"] * len(gaps),
            "X59": sha(encode([y for x, y in eng_timing.chain()])),
        }
    )
    rtl = obj["rtl"]
    by_pin = {
        (x["a"], x["c"], x["d"], x["f"], x["w"]): int(not y[0])
        for x, y, _ in rows["bank"]
    }
    expected = [by_pin[tuple(p[1:])] for p in eng_rtl.bank_rows()]
    require(
        rtl["bank"]["engine_match"] is True
        and int(sum(expected)) == 24
        and encode(rtl["bank"]["failed"]) == encode(expected)
    )
    require(valid(rtl["bank"]["sha256"]))
    sdram = rtl["sdram"]
    trials = sdram["trials"]
    require(
        sdram["strict_ticks"] == len(eng_rtl.stimuli())
        and sdram["legacy_ticks"] == 2108
    )
    require(sha(encode(eng_rtl.reference_lines())) == trials["control"]["sha256"])
    require(
        sdram["killed_old"] == sum(not r["legacy_pass"] for r in trials.values()) == 4
    )
    require(
        sdram["killed_strict"]
        == sum(bool(r["strict_failures"]) for r in trials.values())
        == 11
    )
    require(
        set(trials)
        == {
            "control",
            "low",
            "high",
            "wrong_bank",
            "wrong_address",
            "address_zero",
            "early",
            "one_early",
            "one_late",
            "read_inverted",
            "write_inverted",
            "late_refresh",
        }
    )
    for name, needle in {
        "low": "clock_high",
        "high": "clock_low",
        "wrong_bank": "bank",
        "wrong_address": "address",
        "address_zero": "address",
        "early": "command",
        "one_early": "command",
        "one_late": "command",
        "late_refresh": "command",
        "read_inverted": "read",
        "write_inverted": "write",
    }.items():
        require(needle in trials[name]["strict_failures"])
    for k, r in trials.items():
        require(
            valid(r["sha256"]) and not (set(r["strict_failures"]) - set(eng_rtl.FIELDS))
        )
        require((not r["strict_failures"]) == (k == "control"))
        require(
            r["legacy_pass"]
            == (
                k not in {"one_late", "read_inverted", "write_inverted", "late_refresh"}
            )
        )
    for name, n in (("control", 33), ("swap", 0)):
        t = rtl["fifo"][name]
        require(
            t["old"] == t["total"] == 33 and t["strict"] == n and valid(t["sha256"])
        )
    status = obj["state"]
    require(
        status["n"] == len(rows["state"]) == 64
        and status["equivalent"] == 32
        and status["old_key_hits"] == 56
        and status["slack_only_missed"] == 0
        and valid(status["sha256"])
    )
    lite = obj["lite"]
    legacy = read("results/v7/litedram.json")
    require(
        lite["replayed_six"] is True
        and lite["independent_repos"] == 1
        and lite["new_fixes"] == 0
    )
    require(set(lite["expanded"]) == set(legacy) and lite["prior"] == 22)
    require(
        lite["expanded_total"]
        == sum(r["before"]["tests"] for r in lite["expanded"].values())
        == 32
    )
    expected_extra = {"481": 3, "475": 2, "491": 3, "460": 2}
    patches = read("data/v6/litedram.json")
    for k, t in lite["expanded"].items():
        require(t["files"] == eng_lite.CORE.get(k, patches[k]["changed"]))
        require(
            t["before"]["tests"]
            == legacy[k]["base"]["tests"] + expected_extra.get(k, 0)
        )
        a, b = t["before"], t["after"]
        require(not a["passed"] and a["failed"] and b["passed"] and not b["failed"])
        require(
            a["skipped"] == b["skipped"] == 0
            and a["tests"] == b["tests"] >= legacy[k]["base"]["tests"]
        )
    return True


def replay():
    result = {
        "policy": policy(),
        "controls": controls(suites()),
        "timing": eng_timing.check_native(),
        "rtl": eng_rtl.native(),
        "state": eng_state.native(),
        "lite": eng_lite.replay(),
    }
    verify(result)
    return result


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        output(replay())
    elif args == ["verify"]:
        output(verify())
    elif args[0] == "packet" and len(args) < 3:
        output(packet(suites(*map(int, args[1:]))))
    elif args[0] == "score" and 2 <= len(args) <= 3:
        output(score(suites(*map(int, args[2:])), read(args[1])))
    else:
        raise SystemExit(
            "usage: python -m v16.engineering [verify|packet [seed]|score JSON [seed]]"
        )

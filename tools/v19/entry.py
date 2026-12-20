"""One public input format, with distinct grading units per lane."""

import json
from collections import Counter, defaultdict
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from v4 import quant
from v6.seal import unique
from v11.core import encode, require, sha

from . import integrity, score, tasks

PUBLIC = 19019
LANES = ("foundation", "theory", "engineering")
CONTRACT = Path("data/v19/contract.txt")


def parse(raw):
    require(len(raw) <= (2 << 20))

    def invalid(_):
        raise ValueError("non-finite")

    obj = json.loads(
        raw, object_pairs_hook=unique, parse_float=Decimal, parse_constant=invalid
    )
    require(type(obj) == dict)
    return obj


@lru_cache(None)
def material(split, supplement=True):
    rows = tasks.make(PUBLIC, split)
    if split == "challenge" and supplement:
        # First public cut admitted an ECO solver that ignored conflicts.
        # Add explicit sensitivity pairs. Leave the original cut reproducible.
        for i in range(4):
            a, b, c = i % 3, (i + 1) % 3, (i + 2) % 3
            h = 2 + i
            cells = [None] * 3
            cells[a] = [[h, 1], [0, 0]]
            cells[b] = [[0, 0], [h, 1]]
            cells[c] = [[h, 2], [h, 2]]
            area = [1, 1, 1]
            area[c] = 3 + i
            for j in (b, c):
                x = {
                    "kind": "eco",
                    "paths": [[-h, 3], [-h, 3]],
                    "area": area,
                    "cells": cells,
                    "conflicts": [[a, j]],
                    "budget": 2,
                }
                rows.append(
                    {
                        "id": sha(encode(x))[:24],
                        "x": x,
                        "y": tasks.SOLVE["eco"](x),
                        "group": "eco/mutex",
                        "mode": "opposite",
                        "pair": f"mutex-{i}",
                    }
                )
        rows.sort(key=lambda r: sha(encode(r["id"])))
    return rows


def selection(lane, split):
    require(lane in LANES and split in tasks.SPLITS)
    if lane == "foundation":
        require(split == "dev")
        # ID is opaque. Keys in a candidate's output are these IDs.
        return {sha(encode(["v19", k]))[:24]: v for k, v in quant.cases().items()}
    return [
        r
        for r in material(split)
        if (r["x"]["kind"] in tasks.THEORY) == (lane == "theory")
    ]


def packet(lane, split="dev"):
    rows = selection(lane, split)
    if lane == "foundation":
        cases = [
            {
                "id": k,
                "input": v["prompt"]
                .replace('{"id":"<id>",', "{")
                .replace("按给定 ID 和指定单位仅答一行 JSON。", "按指定单位作答。")
                .replace(
                    "Return a single JSON line using the given ID and exact unit.",
                    "Use the exact unit.",
                ),
            }
            for k, v in sorted(rows.items())
        ]
        instructions = "Return one JSON object keyed by id. Each value contains only value and unit. Counts require integer JSON tokens."
    else:
        cases = [{"id": r["id"], "input": r["x"]} for r in rows]
        _, *parts = CONTRACT.read_text().strip().split("\n\n")
        selected = [
            text
            for text in parts
            if (text.split(".")[0] in tasks.THEORY) == (lane == "theory")
        ]
        instructions = (
            "Return one JSON object keyed by id. Each value is a flat array for x=input. "
            "First element boolean, remaining elements exact integers. Include the full witness even on failure. "
            "Indices and mask bits start at 0 unless specified. Use only these stipulated rules.\n\n"
            + "\n\n".join(selected)
        )
    visible = {
        "lane": lane,
        "split": split,
        "instructions": instructions,
        "cases": cases,
    }
    return {**visible, "pin": sha(encode(visible))}


def foundation(rows, answers):
    require(type(answers) == dict and answers.keys() <= rows.keys())
    counts = Counter()
    families = defaultdict(lambda: [0, 0])
    for i, r in rows.items():
        a = answers.get(i)
        state = quant.check(r, a)
        if state == "pass" and r["unit"] in quant.EXACT and type(a["value"]) != int:
            state = "format"
        counts[r["language"] + "_" + state] += 1
        if r["language"] == "zh":
            row = families[r["family"]]
            row[0] += int(state == "pass")
            row[1] += 1
    return {
        "zh_pass": counts["zh_pass"],
        "en_pass": counts["en_pass"],
        "zh": 300,
        "en": 20,
        "counts": dict(counts),
        "families": dict(sorted(families.items())),
        "macro": sum(a / b for a, b in families.values()) / len(families),
        "rankable": False,
        "use": "admission",
    }


def evaluate(lane, answers, pin, split="dev"):
    require(packet(lane, split)["pin"] == pin)
    rows = selection(lane, split)
    return (
        foundation(rows, answers)
        if lane == "foundation"
        else score.grade(rows, answers)
    )


def control():
    f = selection("foundation", "dev")
    answer = {
        k: {
            "value": int(r["value"]) if r["unit"] in quant.EXACT else r["value"],
            "unit": r["unit"],
        }
        for k, r in f.items()
    }
    result = {"foundation": foundation(f, answer), "legacy_pins": integrity.restore()}
    for split in tasks.SPLITS:
        rows = material(split)
        good = score.grade(rows, {r["id"]: r["y"] for r in rows})
        good["no_witness"] = score.grade(rows, {r["id"]: [r["y"][0]] for r in rows})[
            "metrics"
        ]
        good["attacks"] = {
            k: score.attack([r for r in rows if r["x"]["kind"] == k])
            for k in tasks.ENGINEERING
        }
        good["n"] = len(rows)
        good["sha256"] = sha(encode(rows))
        good["groups"] = sorted({r["group"] for r in rows})
        result[split] = good
    require(not set(result["dev"]["groups"]) & set(result["challenge"]["groups"]))
    return result

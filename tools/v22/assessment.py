"""Repartition public v19 challenge pairs without changing any reference answers."""

import json

from v19 import entry, score, tasks
from v20.source import load, need, seal, unique

from .gdpx import DATA

LOCAL = ("L1", "L2", "L3")


def catalog():
    layers = load(DATA / "layers.json")
    need(list(layers) == [*LOCAL, "L4"] and not layers["L4"]["kinds"])
    kinds = [k for layer in LOCAL for k in layers[layer]["kinds"]]
    need(sorted(kinds) == sorted(tasks.ALL), "cover each local kind exactly once")
    return layers


def sources():
    overlay = {}
    for layer, spec in catalog().items():
        for group in spec["sources"]:
            for key in group["ids"]:
                need(key not in overlay, "ambiguous source " + key)
                overlay[key] = {
                    "layer22": layer,
                    "mode22": group["mode"],
                    "update22": group["note"],
                    "evidence22": group["evidence"],
                }
    need(overlay["B001"]["layer22"] == "L1" and overlay["B001"]["mode22"] == "外部参照")
    return overlay


def groups(layer):
    need(layer in LOCAL, "only local public L1–L3 tasks can be dispatched")
    kinds = catalog()[layer]["kinds"]
    rows = [r for r in entry.material("challenge") if r["x"]["kind"] in kinds]
    pairs = score.bundles(rows)
    need(all(a["x"]["kind"] == b["x"]["kind"] for a, b in pairs))
    return pairs


def packet(layer, side):
    need(side in ("A", "B"))
    pairs = groups(layer)
    cases = []
    for pair in pairs:
        ordered = sorted(pair, key=lambda r: seal(["v22", r["id"]]))
        r = ordered["AB".index(side)]
        cases.append({"id": r["id"], "input": r["x"]})
    cases.sort(key=lambda c: seal([side, c["id"]]))
    kinds = catalog()[layer]["kinds"]
    rules = [
        s
        for s in entry.CONTRACT.read_text().strip().split("\n\n")[1:]
        if s.split(".")[0] in kinds
    ]
    need(len(rules) == len(kinds))
    prompt = (
        "Return one JSON object keyed by id. Each value is a flat array for input x. "
        "Give the boolean first and exact integers after it, including all witnesses "
        "even on failure. Use zero-based indices and bits unless stated otherwise."
    )
    form = {
        "origin": "dram_bench_local",
        "version": "0.22.0",
        "layer": layer,
        "side": side,
        "instructions": "\n\n".join([prompt, *rules]),
        "cases": cases,
    }
    return {**form, "pin": seal(form)}


def evaluate(layer, answers, pin_a, pin_b):
    need(
        [pin_a, pin_b] == [packet(layer, side)["pin"] for side in "AB"], "form mismatch"
    )
    rows = [r for pair in groups(layer) for r in pair]
    return {
        "layer": layer,
        "origin": "dram_bench_local",
        "form_pins": [pin_a, pin_b],
        "production_allowed": False,
        **score.grade(rows, answers),
    }


def grade_forms(layer, submissions):
    """Verify the actual exam copies and keep the two answer namespaces separate."""
    answers, pins = {}, []
    for side, (form, answer) in zip("AB", submissions, strict=True):
        with form.open("rb") as fh:
            raw = fh.read(2**21 + 1)
        need(len(raw) <= 2**21, "oversize form")
        expected = packet(layer, side)
        supplied = json.loads(raw, object_pairs_hook=unique)
        need(seal(supplied) == seal(expected), "form or version mismatch")
        with answer.open("rb") as fh:
            payload = entry.parse(fh.read(2**21 + 1))
        need(
            payload.keys() <= {r["id"] for r in expected["cases"]},
            "wrong form for answer",
        )
        answers.update(payload)
        pins.append(expected["pin"])
    return evaluate(layer, answers, *pins)

"""Corroborate local equations with versioned engines. Only generated inputs go to tools."""

import re
import subprocess
import sys
import tempfile
from collections import Counter
from itertools import product
from pathlib import Path

from v6 import ddr
from v7 import protocol
from v11.core import encode, require, sha
from v12 import timing as device
from v15 import state
from v16.eng_state import BLOCKS


def boundaries():
    cells = []
    for r in ddr.cases():

        def probe(delta, r=r):
            return [
                not protocol.violations(
                    r["speed"],
                    r["width"],
                    r["prefix"],
                    [t, *r["query"]],
                    (r["rule"], delta) if delta else None,
                )
                for t in r["ticks"]
            ]

        ref = probe(0)
        require(
            ref == r["expected"]
            and (probe(-1) == ref) == r["masked"]
            and probe(1) != ref
        )
        cells.append(
            {
                k: r[k]
                for k in (
                    "id",
                    "speed",
                    "width",
                    "rule",
                    "ticks",
                    "source_table",
                    "first_beat_gap",
                    "derivation",
                )
            }
            | {
                "source_sha256": device.VENDOR_SHA,
                "trace": sha(encode(r)),
                "observed": ref,
                "relaxed": probe(-1),
                "tightened": probe(1),
                "independent": not r["masked"],
            }
        )
    return {
        "cells": cells,
        "mutations": 2 * len(cells),
        "masked": sum(not c["independent"] for c in cells),
        "basis": "v6 vendor timing and single rank issue convention; no normative transcript",
        "jedec_coverage": None,
        "certified": False,
    }


def alternate(rows):
    """Alternative slow checks of the full feasible sets without using the generator's solvers."""
    counts = Counter()
    for r in rows:
        x = r["x"]
        k = x["kind"]
        possible = []
        if k == "repair":
            nr, nc = x["rows"], x["cols"]
            for b in range(1 << (nr + nc)):
                if any(b & (1 << i) for i in x["blocked"]):
                    continue
                u, v = b % (1 << nr), b >> nr
                if u.bit_count() > x["spares"][0] or v.bit_count() > x["spares"][1]:
                    continue
                left = {
                    (a, j, t)
                    for a, j, t in x["faults"]
                    if not (b & (1 << a) or b & (1 << (nr + j)))
                }
                if len(left) == len({(x["links"][a][j], t) for a, j, t in left}):
                    possible.append((b.bit_count(), len(left), u, v))
            if possible:
                n, f, u, v = min(possible)
                y = [n <= x["budget"], n, u, v, f]
            else:
                y = [False, -1, -1, -1, -1]
        elif k == "screen":
            ref = dict(x["ref"])
            good = bad = unknown = 0
            seen = set()
            for die, site, v in reversed(x["sites"]):
                if die in seen:
                    continue
                seen.add(die)
                if site not in ref:
                    unknown += 1
                elif ref[site] + x["lo"] <= v <= ref[site] + x["hi"]:
                    good += 1
                else:
                    bad += 1
            y = [good >= x["needed"], good, bad, unknown]
        elif k == "eco":
            for use in product((0, 1), repeat=len(x["cells"])):
                if any(use[a] + use[b] > 1 for a, b in x["conflicts"]):
                    continue
                margins = [z[:] for z in x["paths"]]
                for on, cell in zip(use, x["cells"]):
                    if on:
                        for m, (h, s) in zip(margins, cell):
                            m[0] += h
                            m[1] -= s
                slack = min(map(min, margins))
                if slack >= 0:
                    possible.append(
                        (
                            sum(t * w for t, w in zip(use, x["area"])),
                            -slack,
                            sum(z << i for i, z in enumerate(use)),
                        )
                    )
            if possible:
                cost, slack, mask = min(possible)
                y = [cost <= x["budget"], cost, mask, -slack]
            else:
                y = [False, -1, -1, -1]
        else:
            continue
        require(encode(y) == encode(r["y"]))
        counts[k] += 1
    return dict(counts)


def memory(rows):
    sys.path[:0] = [str(device.RAM / "python"), str(device.RAM)]
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    refs = device.ram_check()
    d = list(protocol.native(ddr.cases()))
    act = []
    edges = []
    for r in rows:
        x, y = r["x"], r["y"]
        if x["kind"] == "ddr":
            act.append(dict(x, id=r["id"], expected=[not z for z in y[1:]]))
        if x["kind"] != "chain":
            continue
        f = x["family"]
        cfg = getattr(ramulator.dram, f)(
            org_preset=x["org"],
            timing_preset=x["preset"],
            **x["options"],
            **x["override"],
        )
        q = x["query"]
        addr = (
            device.ALL
            if q.endswith("ab")
            else (-1, 0, 0, 0)
            if q.endswith("sb")
            else device.A
        )
        h = [(c, device.A, t) for c, t in x["prefix"]]
        obs = device.probe(
            DeviceUnderTest(cfg), f, h, q, addr, x["ticks"] + [y[1] - 1, y[1]]
        )
        device.require(obs == "".join(map(str, y[2:])) + "01", str((x, obs, y)))
        edges.append(obs)
    check = list(protocol.native(act))
    return {
        "ramulator": refs,
        "atomic": len(d) * 3,
        "ddr": len(check) * 3,
        "chain": len(edges) * 5,
        "trace": sha(encode(edges)),
    }


def constraints(rows):
    lib = state.source("nangate.lib").resolve()
    seen = changed = flip = 0
    for block, pin, out in BLOCKS:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (state.pmu if block == "pmu" else state.netlist)(root, lib)
            refs = {}
            for r in rows:
                x = r["x"]
                if x.get("block") != block:
                    continue
                key = tuple(x["reference"])
                if key not in refs:
                    refs[key] = state.analyze(
                        root, lib, block, pin, out, x["reference"]
                    )
                a = refs[key]
                b = state.analyze(root, lib, block, pin, out, x["candidate"])
                eq = a["state"] == b["state"]
                require(a["stable"] and b["stable"] and eq == r["y"][0])
                seen += 1
                changed += not eq
                flip += not eq and a["slack"] != b["slack"]
    return {"seen": seen, "changed": changed, "slack_changed": flip}


def analog(rows):
    caps = {
        r["x"]["cap_fF"]: r["x"]["measurements"]
        for r in rows
        if r["x"]["kind"] == "circuit"
    }
    for cap, m in caps.items():
        deck = f"""RC diagnostic, 1k, complementary pulses
V1 in 0 PULSE(0 1 100p 0.01p 0.01p 9n 20n)
V2 inv 0 PULSE(1 0 100p 0.01p 0.01p 9n 20n)
R1 in a 1000
C1 a 0 {cap}f
R2 inv b 1000
C2 b 0 {cap}f
.tran 1p 3n
.meas tran high FIND v(a) AT=1.1n
.meas tran low FIND v(b) AT=1.1n
.meas tran delay TRIG v(in) VAL=0.5 RISE=1 TARG v(a) VAL=0.5 RISE=1
.end
"""
        log = subprocess.run(
            ["ngspice", "-n", "-b"],
            input=deck,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        for k, mul in [("high", 1000), ("low", 1000), ("delay", 1e12)]:
            v = float(re.search(r"(?m)^" + k + r"\s*=\s*([.0-9eE+-]+)", log)[1]) * mul
            require(abs(v - m[k]) < 0.55)
    return {"loads": len(caps), "checked": 3 * len(caps), "imposed": ["z", "supply"]}


def bottom_up(x, table):
    # State digits 0=eliminated, 1=honest only, 2=one substitution left.
    hypotheses = x["hypotheses"]
    tests = []
    for v, idx in zip(table, x["observe"], strict=True):
        traces = [tuple(v[h][a] for a in idx) for h in hypotheses]
        tests.append([[int(a != b) for a in traces] for b in set(traces)])
    result = {}
    full = x["lies"] + 1
    for s in product(range(full + 1), repeat=len(hypotheses)):
        if sum(q > 0 for q in s) <= 1:
            result[s] = 0
            continue
        costs = []
        for branches, w in zip(tests, x["costs"], strict=True):
            nxt = [
                tuple(max(0, q - j) for q, j in zip(s, delta, strict=True))
                for delta in branches
            ]
            costs.append(w + max(result.get(z, float("inf")) for z in nxt))
        result[s] = min(costs)
    c = result[(full,) * len(hypotheses)]
    return (
        [False, -1, -1, 0]
        if c == float("inf")
        else [c <= x["budget"], c, costs.index(c), costs.count(c)]
    )


def rtl(rows):
    from .dv import simulate

    vectors = []
    reset = "0 1 0 0 0 0 0 0"
    bank = []
    cases = []
    streams = {}
    for r in rows:
        x = r["x"]
        if x["kind"] == "bank":
            require(x["policy"] in ("fifo", "ready"))
            bank.append(r)
            vectors.append(reset)
            for t in range(64):
                ready = sum(
                    1 << j
                    for j, request in enumerate(x["requests"])
                    if max(request) <= t
                )
                vectors.append(
                    f"{int(x['policy'] == 'ready')} 0 {int(t in x['stall'])} {ready} 0 0 0 0"
                )
        elif x["kind"] == "dv":
            cases.append(r)
            for seq in x["tests"]:
                for h in x["hypotheses"]:
                    streams[encode(seq), h] = seq
    for (_, h), seq in streams.items():
        vectors.append(reset)
        for t, (a, b) in enumerate(seq, 1):
            vectors.append(f"2 0 0 0 {a} {b} {h} {t}")
    src = Path(__file__).with_name("probes.sv").resolve()
    with tempfile.TemporaryDirectory() as temp:
        Path(temp, "vectors").write_text("\n".join(vectors) + "\n")
        subprocess.run(
            ["iverilog", "-g2012", "-s", "tb", "-o", "sim", str(src)],
            cwd=temp,
            timeout=30,
            check=True,
        )
        log = subprocess.run(
            ["vvp", "sim"],
            cwd=temp,
            timeout=45,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    raw = [int(v) for v in log.splitlines() if re.fullmatch("-?[0-9]+", v)]
    values = iter(raw)
    for r in bank:
        seq = [next(values) for _ in range(64)]
        t = seq.index(0)
        require([t <= r["x"]["deadline"], t, *[v for v in seq if v != -1]] == r["y"])
    table = {}
    for key, seq in streams.items():
        view = [next(values) for _ in seq]
        require(simulate(seq, key[1]) == view)
        table[key] = view
    require(next(values, None) is None)
    for r in cases:
        x = r["x"]
        traces = [
            {h: table[encode(seq), h] for h in x["hypotheses"]} for seq in x["tests"]
        ]
        require(bottom_up(x, traces) == r["y"])
    return {
        "bank": len(bank),
        "dv": len(cases),
        "distinct_traces": len(streams),
        "cycles": len(raw),
        "trace": sha(encode(raw)),
    }


def run(rows):
    return {
        "theory": alternate(rows),
        "ram": memory(rows),
        "rtl": rtl(rows),
        "analog": analog(rows),
        "sta": constraints(rows),
        "scope": "Generated contracts only. No JEDEC or device validation.",
    }

"""Pinned public engineering controls. Candidate source is executed only inside box.run."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import box
from v3 import timing as sta
from v6 import rd

from . import recovery as recover
from .external import R, S, asset, digest, read, require, sha

MARK = {
    907: "TESTBENCH PASS",
    2420: "TB_PASS",
    4625: "TB_CHECK_PASS: prim_fifo_sync reset behavior matches expectation",
}
TOP = {907: "ibex_prefetch_buffer", 2420: "prim_fifo_sync_empty_tb", 4625: "tb"}
FIFO = "hw/ip/prim/rtl/prim_fifo_sync.sv"
ALLOWED = {
    907: ["rtl/ibex_fetch_fifo.sv", "rtl/ibex_prefetch_buffer.sv"],
    2420: [FIFO],
    4625: [FIFO],
}
TASK = {
    907: "The fetch unit inserts a bubble when fetching consecutive unaligned instructions. Restore immediate refill and preserve queue ordering.",
    2420: "An empty queue may expose stale data after a pop. Restore zero on empty while retaining incoming fall-through bypass and stored data.",
    4625: "A synchronous queue can accept data during reset. Suppress write-ready during reset and support normal traffic as soon as reset ends.",
}


def verdict(n, rc, text):
    return (
        rc == 0
        and text.splitlines().count(MARK[n]) == 1
        and not re.search(r"FAIL|%Error|FATAL", text)
    )


def widen(text):
    return (
        text.replace("[7:0]", "[15:0]")
        .replace("Width(8)", "Width(16)")
        .replace("8'hA5", "16'hC9A5")
        .replace("8'h3C", "16'hE43C")
        .replace("8'h00", "16'h0000")
    )


def chain(checks, handoff):
    return len(checks) == 3 and all(x is True for x in checks) and handoff is True


def validate_patch(n, files):
    require(type(files) == dict and files and set(files) <= set(ALLOWED[n]))
    for k, t in files.items():
        require(type(t) == str and 0 < len(t) <= 120000)
        # No new system tasks, directives, DPI imports or simulation-only hooks.
        original = asset(str(n) + "/" + k).read_text()
        pattern = (
            r"(?m)^.*(?:\$|\x60|\b(?:initial|final|bind|force|import|export)\b).*$"
        )
        require(all(x in original.splitlines() for x in re.findall(pattern, t)))
        require(
            not any(
                s in t
                for s in (
                    "TB_PASS",
                    "TESTBENCH PASS",
                    "TB_CHECK_PASS",
                    "verilator public",
                )
            )
        )


def hwe_source(n, d):
    require(n in MARK)
    for k in S:
        if k.startswith(str(n) + "/"):
            dest = d / k.split("/", 1)[1]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(asset(k), dest)
    (d / "TASK.md").write_text(
        TASK[n]
        + "\nSubmit changed source files only as a JSON path to content mapping.\n"
    )


def extract(n):
    rows = [json.loads(l) for l in asset("hwe.jsonl").read_text().splitlines()]
    require(len(rows) == 417)
    [r] = [
        r
        for r in rows
        if r["number"] == n
        and r["org"] == "lowRISC"
        and r["repo"] == ("ibex" if n == 907 else "opentitan")
    ]
    require(all(r["base"]["sha"] in S[str(n) + "/" + p]["url"] for p in ALLOWED[n]))
    tb = r["tb_script"].split("<<'EOF'\n", 1)[1].split("\nEOF", 1)[0] + "\n"
    return r["fix_patch"], tb


def simulate(n, d, tb, control):
    top = TOP[n]
    cpp = n == 907
    out = "sim_main.cpp" if cpp else top + ".sv"
    (d / out).write_text(tb)
    inc = "vendor/lowrisc_ip/prim/rtl" if cpp else "hw/ip/prim/rtl"
    modes = (
        ["--cc", "--exe", "--build"]
        if cpp
        else ["--binary", "--timing", "--timescale", "1ns/1ps"]
    )
    files = ([inc + "/prim_util_pkg.sv"] if n == 4625 else []) + ALLOWED[n] + [out]
    args = [
        *modes,
        "-j",
        "3",
        "-Wno-fatal",
        "-Wno-DECLFILENAME",
        "--top-module",
        top,
        "-I" + inc,
        *files,
    ]
    if control:
        # Restricted to hash-verified public sources and fixed upstream diffs. Never run downloaded shell.
        tool = shutil.which("verilator-cli") or "verilator"
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(d),
            "TMPDIR": str(d),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        b = subprocess.run(
            [tool, *args],
            cwd=d,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=180,
        )
        if b.returncode:
            raise RuntimeError((b.stdout + b.stderr)[-1250:])
        proc = subprocess.run(
            ["obj_dir/V" + top],
            cwd=d,
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        shutil.rmtree(d / "obj_dir")
    else:
        script = (
            "cp -R /work/. /tmp && cd /tmp && verilator "
            + shlex.join(args)
            + " && ./obj_dir/V"
            + top
        )
        proc = box.run(
            ["/bin/sh", "-ec", script], d, leaf=False, big_rtl=True, timeout=180
        )
    text = proc.stdout + proc.stderr
    return {
        "passed": verdict(n, proc.returncode, text),
        "rc": proc.returncode,
        "tb_sha256": sha(tb.encode()),
        "log_sha256": sha(text.encode()),
        "marker": next(
            (x[:160] for x in text.splitlines() if "FAIL" in x or MARK[n] in x),
            "missing",
        ),
    }


_REFERENCE = object()


def hardware(n, submission=_REFERENCE):
    # Only an internal call with the argument omitted may run the trusted reference.
    reference = submission is _REFERENCE
    if not reference:
        validate_patch(n, submission)
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        hwe_source(n, d)
        patch, tb = extract(n)
        result = {}
        if n == 4625:
            # A two-state reset initialized at zero has no falling edge before the first check.
            require(tb.count("rst_ni = 1'b0;") == 1)
            original = tb
            tb = tb.replace("rst_ni = 1'b0;", "rst_ni = 1'b1; #1; rst_ni = 1'b0;")
        if reference:
            if n == 4625:
                result["original_base"] = simulate(n, d, original, True)
            result["base"] = simulate(n, d, tb, True)
            require(not result["base"]["passed"] and "FAIL" in result["base"]["marker"])
            subprocess.run(
                [
                    "git",
                    "apply",
                    "--no-index",
                    *["--include=" + x for x in ALLOWED[n]],
                    "-",
                ],
                cwd=d,
                input=patch,
                text=True,
                check=True,
            )
        else:
            for k, v in submission.items():
                (d / k).write_text(v)
        if reference and n == 4625:
            result["original_fixed"] = simulate(n, d, original, True)
        result["repair"] = simulate(n, d, tb, reference)
        if n != 907:
            result["width16"] = simulate(n, d, widen(tb), reference)
        result["delivered"] = all(
            r["passed"] for k, r in result.items() if k in ("repair", "width16")
        )
        result["scope"] = (
            "FIFO subset only" if n == 4625 else "reduced dependency closure"
        )
        return result


def lite_controls():
    summary = {}
    for n in rd.CASES:
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            final = rd.source(n, "final")
            shutil.copytree(final / "test", d / "test")
            tests = ["test.test_" + rd.MODULES[n] + "." + k for k in rd.CASES[n]]

            def run(tests=tests, d=d, t=t):
                p = subprocess.run(
                    [sys.executable, "-B", "-m", "unittest", *tests],
                    cwd=d,
                    env={"PATH": os.environ["PATH"], "HOME": t},
                    capture_output=True,
                    text=True,
                    timeout=100,
                    check=False,
                )
                m = re.search(r"Ran (\d+) tests? in", p.stderr)
                if (
                    not m
                    or (
                        "ImportError" in p.stderr
                        and "cannot import name 'column_guard'" not in p.stderr
                    )
                    or "ModuleNotFoundError" in p.stderr
                ):
                    raise RuntimeError(p.stderr[-700:])
                return {
                    "passed": p.returncode == 0 and p.stderr.strip().endswith("OK"),
                    "tests": int(m[1]),
                    "failures": p.stderr.count("FAIL: "),
                    "errors": p.stderr.count("ERROR: "),
                }

            shutil.copytree(rd.source(n, "base") / "litedram", d / "litedram")
            row = summary[str(n)] = {"base": run()}
            changed = read(rd.ROOT)[str(n)]["changed"]
            for f in changed:
                path = Path("litedram") / f
                require(path.suffix == ".py")
                shutil.copyfile(final / path, d / path)
            row["repair"] = run()
            if n == 481:
                (d / "test/guard.py").write_text(rd.TEST)
                tests.append("test.guard")
                row["missing_feature"] = run()
                init = d / "litedram/__init__.py"
                init.write_text(init.read_text() + rd.FEATURE)
                row["extension"] = run()
                original = (d / "test/test_init.py").read_text()
                alt = shifted(original)
                (d / "test/test_shift.py").write_text(alt)
                tests.append("test.test_shift.TestInit.test_ddr4_tccd_l")
                package = d / "litedram"
                shutil.make_archive(t + "/handoff", "zip", d, "litedram")
                shutil.rmtree(package)
                shutil.unpack_archive(t + "/handoff.zip", d)
                row["restarted"] = run()
                row["handoff"] = digest(
                    {
                        str(p.relative_to(package)): sha(p.read_bytes())
                        for p in sorted(package.rglob("*.py"))
                    }
                )
                row["delivered"] = chain(
                    [row[k]["passed"] for k in ("repair", "extension", "restarted")],
                    bool(row["handoff"]),
                )
    return summary


def measure(cells, load):
    require(
        type(cells) == list
        and len(cells) == 3
        and all(type(x) == int and x in sta.DRIVES for x in cells)
        and type(load) == int
        and 0 < load < 100
    )
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        shutil.copyfile(asset("nangate.lib"), d / "typ.lib")
        nets = ["a", "x1", "x2", "z"]
        net = "module top(input a,output z);\nwire x1,x2;\n"
        for i, drive in enumerate(cells):
            net += f"BUF_X{drive} U{i}(.A({nets[i]}),.Z({nets[i+1]}));\n"
        (d / "top.v").write_text(net + "endmodule\n")
        (d / "run.tcl").write_text(f"""read_liberty typ.lib
read_verilog top.v
link_design top
set_input_transition 0.025 [get_ports a]
set_load {load} [get_ports z]
set_max_delay 0.200 -from [get_ports a] -to [get_ports z]
set_min_delay 0.020 -from [get_ports a] -to [get_ports z]
report_checks -path_delay min_max -digits 5
exit
""")
        proc = subprocess.run(
            ["sta", "-no_init", "-exit", "run.tcl"],
            cwd=t,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        hits = re.findall(
            r"^\s+([0-9.]+)\s+data arrival time", proc.stdout, re.MULTILINE
        )
        if len(hits) != 2 or proc.returncode or "Error:" in proc.stderr:
            raise RuntimeError((proc.stderr[-200:], proc.stdout[-160:]))
        return [int(Decimal(x) * 100000) for x in hits]


def timing(x):
    if (
        type(x) != list
        or len(x) != 3
        or any(
            type(row) != list
            or len(row) != 3
            or any(type(v) != int or v not in sta.DRIVES for v in row)
            for row in x
        )
    ):
        return {"passed": False, "stage": "format"}
    readings = [
        [measure(row, load) for load in pair] for row, pair in zip(x, sta.PATHS)
    ]
    bounds = [[min(y[0] for y in row), max(y[1] for y in row)] for row in readings]
    slacks = [[lo - a, b - hi] for (lo, hi), (a, b) in zip(bounds, sta.TARGETS)]
    budget = 32 - sum(map(sum, x))
    return {
        "arrivals": bounds,
        "slacks": slacks,
        "budget_left": budget,
        "passed": min([value for pair in slacks for value in pair] + [budget]) >= 0,
        "measurements": readings,
    }


def eco(answer):
    # New project per attempt. No paths, commands or Tcl provided by candidates.
    import klayout.db as k

    if type(answer) != dict or set(answer) != {"cells", "offsets"}:
        return {"passed": False, "stage": "format"}
    sta_run = timing(answer["cells"])
    log = {"passed": False, "stage": "timing", "sta": sta_run}
    if not sta_run["passed"]:
        return log
    off = answer["offsets"]
    log["stage"] = "layout"
    if (
        type(off) != list
        or len(off) != 3
        or any(type(x) != int or not 200 <= x <= 9000 or x % 100 for x in off)
    ):
        return log
    if min(abs(x - y) for i, x in enumerate(off) for y in off[i + 1 :]) < 400:
        return log
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        for i, x in enumerate(off):
            require(recover.edit(d, "eco" + str(i), i, x) == i + 1)
        recover.inspect(d, off)
        l = k.Layout()
        l.read(str(d / "current.gds"))
        v = k.Region(l.top_cell().begin_shapes_rec(l.layer(2, 0)))
        m = k.Region(l.top_cell().begin_shapes_rec(l.layer(1, 0)))
        require(
            v.count() == 3
            and v.space_check(200).is_empty()
            and (v.sized(200) - m).is_empty()
        )
        (d / "current.gds").write_bytes(b"incomplete")
        require(recover.edit(d, "eco2", 2, off[2]) == 3)
        recover.inspect(d, off)
        log.update(
            passed=True,
            stage="restarted",
            version=3,
            geometry_sha256=digest(sorted(off)),
            drc="3 vias, spacing and enclosure >=200nm",
        )
    return log


def attempts(seq):
    require(type(seq) == list and 1 <= len(seq) <= 4)
    history = []
    for answer in seq:
        result = eco(answer)
        history.append({"input": answer, "result": result})
        if result["passed"]:
            break
    return {"history": history, "delivered": history[-1]["result"]["passed"]}


def eda_controls():
    sweep = read(R / "sweep.json")["trace"]
    prior = read("results/v6/closure.json")["final"]
    final = certificate(sweep, 32)["solution"]
    offsets = [400, 1000, 2000]
    return {
        "old_candidate_now": timing(prior),
        "original": certificate(sweep, 28),
        "development": certificate(sweep, 32),
        "trial": attempts(
            [
                {"cells": [[1] * 3] * 3, "offsets": offsets},
                {"cells": final, "offsets": [400, 600, 2000]},
                {"cells": final, "offsets": offsets},
            ]
        ),
        "crash_replay": recover.run(),
    }


def explore():
    from concurrent.futures import ThreadPoolExecutor
    from itertools import product

    designs = sorted(product(sta.DRIVES, repeat=3), key=sum)

    def one(arg):
        i, c = arg
        low, high = sta.TARGETS[i]
        measurements = [measure(list(c), load) for load in sta.PATHS[i]]
        lo = min(x[0] for x in measurements)
        hi = max(x[1] for x in measurements)
        return {
            "path": i,
            "cells": c,
            "arrival": [lo, hi],
            "hold": lo - low,
            "setup": high - hi,
        }

    with ThreadPoolExecutor(4) as pool:
        trace = list(pool.map(one, product(range(3), designs)))
    best = [
        next(
            (
                list(r["cells"])
                for r in trace
                if r["path"] == i and min(r["hold"], r["setup"]) >= 0
            ),
            None,
        )
        for i in range(3)
    ]
    return {
        "trace": trace,
        "min_drive": best,
        "feasible": all(best) and sum(map(sum, best)) <= 28,
    }


def certificate(trace, budget):
    solution = []
    for i in range(3):
        legal = [
            list(r["cells"])
            for r in trace
            if r["path"] == i and min(r["hold"], r["setup"]) >= 0
        ]
        require(legal)
        solution.append(min(legal, key=sum))
    minimum = sum(map(sum, solution))
    return {
        "minimum": minimum,
        "budget": budget,
        "feasible": minimum <= budget,
        "solution": solution if minimum <= budget else None,
    }


def shifted(original):
    alt = original.replace(
        '(125e6, "1:4")',
        '(133e6, "1:4"), (175e6, "1:4"), (225e6, "1:4"), (140e6, "1:8")',
    )
    require(alt != original)
    return alt


def changes(patch, allowed):
    require(type(patch) == dict and patch and set(patch) <= allowed)
    require(all(type(v) == str and 0 < len(v) <= 500000 for v in patch.values()))
    require(sum(len(v) for v in patch.values()) <= 2000000)


def lite_candidate(submission):
    """Two cumulative change sets. No model-provided code runs on the host."""
    require(type(submission) == list and len(submission) == 2)
    with tempfile.TemporaryDirectory() as t:
        d = Path(t) / "task"
        rd.export(481, d)
        allowed = {str(p.relative_to(d)) for p in (d / "litedram").rglob("*.py")}
        log = []
        for stage, patch in enumerate(submission, 1):
            changes(patch, allowed)
            for name, v in patch.items():
                (d / name).write_text(v)
            log.append(rd.grade(481, d, stage))
            if not log[-1]["passed"]:
                return {"stages": log, "delivered": False}
        package = {k: sha((d / k).read_bytes()) for k in allowed}
        base = str(d.parent / "handoff")
        shutil.make_archive(base, "zip", d, "litedram")
        shutil.rmtree(d / "litedram")
        shutil.unpack_archive(base + ".zip", d)
        require({k: sha((d / k).read_bytes()) for k in allowed} == package)
        shutil.copytree(rd.source(481, "final") / "test", d / "test")
        (d / "test/guard.py").write_text(rd.TEST)
        (d / "test/test_shift.py").write_text(
            shifted((d / "test/test_init.py").read_text())
        )
        tests = ["test.test_init." + test for test in rd.CASES[481]] + [
            "test.guard",
            "test.test_shift.TestInit.test_ddr4_tccd_l",
        ]
        p = box.run(
            [
                "/usr/bin/env",
                "PYTHONPATH=/work:/extra",
                "python3",
                "-m",
                "unittest",
                *tests,
            ],
            d,
            timeout=95,
            leaf=False,
            mounts=[(rd.D / "rdlib", "/extra")],
        )
        ok = (
            p.returncode == 0
            and "Ran 6 tests" in p.stderr
            and p.stderr.strip().endswith("OK")
        )
        log.append({"passed": ok})
        return {
            "stages": log,
            "delivered": chain([s["passed"] for s in log], True),
            "handoff": digest(package),
        }


def session(lines):
    from v6.seal import unique

    history = []
    for _ in range(4):
        raw = next(lines, None)
        if raw is None:
            break
        require(len(raw) < 65536)
        answer = json.loads(raw, object_pairs_hook=unique)
        result = eco(answer)
        history.append({"input": answer, "result": result})
        yield {"history": list(history), "delivered": result["passed"]}
        if result["passed"]:
            break

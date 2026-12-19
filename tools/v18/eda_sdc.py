"""B061 local paired probes: compare delay constraints at export and at each actual pin."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from v11.core import encode, require
from v13.assets import source
from v13.constraint import state
from v14.constraints import netlist
from v17.eda_sdc import system


def bit(i):
    return "[get_ports {temp_celsius_i[" + str(i) + "]}]"


def lines(variant, pin):
    clocks = [
        "create_clock -name M -period 4 [get_ports clk_i]",
        "create_clock -name V -period 4",
    ]
    io = []
    for i in range(8):
        kind = variant if pin == i else ""
        delay = "0.61004" if kind == "fine" else "0.61"
        io.append(f"set_input_delay -max {delay} -clock M {bit(i)}")
        if kind != "omit":
            extra = "" if kind == "overwrite" else "-add_delay "
            io.append(f"set_input_delay -max 0.32 -clock V {extra}{bit(i)}")
        if kind == "cut":
            io.append(f"set_false_path -from {bit(i)}")
        if kind == "pair":
            io.extend(
                [
                    f"set_multicycle_path -setup -end 2 -from {bit(i)}",
                    f"set_multicycle_path -hold -start 1 -from {bit(i)}",
                ]
            )
    reset = ["set_false_path -from [get_ports rst_ni]"]
    if variant == "alias":
        reset = [
            "set_false_path -" + x + " -from [get_ports rst_ni]"
            for x in ["setup", "hold"]
        ]
    return clocks + io + reset


def run(root, lib, variant, pin):
    script = [
        f"read_liberty {{{lib}}}",
        "read_verilog mapped.v",
        "link_design hbm4_ctrl_trefi_ctrl",
        *lines(variant, pin),
    ]
    for i in range(8):
        script += [
            f'puts "MARK {i}"',
            f"report_checks -path_delay max -digits 7 -from {bit(i)}",
        ]
    script += [
        "write_sdc -digits 9 exact.sdc",
        "write_sdc -digits 4 coarse.sdc",
        "exit",
    ]
    (root / "io.tcl").write_text("\n".join(script) + "\n")
    log = system(root, "sta", "-no_init", "-exit", "io.tcl")
    if "Error:" in log or "Warning:" in log:
        raise ValueError(log[:420])
    slacks = []
    for group in log.split("MARK ")[1:]:
        values = re.findall(r"(-?\d+\.\d+)\s+slack", group)
        require(len(values) == 1 or "No paths found" in group)
        slacks.append(float(values[0]) if values else None)
    return {
        "slack": slacks,
        **{k: state((root / (k + ".sdc")).read_text()) for k in ("exact", "coarse")},
    }


def script_verdicts(root, lib, rows, precision):
    runner = Path(__file__).resolve().parents[1] / "v17" / "eda_source.py"
    payload = {k: {"sdc": row[precision]} for k, row in rows.items()}
    child = subprocess.run(
        [sys.executable, "-I", "-B", "-S", runner, lib],
        cwd=root,
        input=encode(payload),
        env={"PATH": os.environ["PATH"], "HOME": str(root)},
        stdout=subprocess.PIPE,
        check=True,
        timeout=45,
    )
    return json.loads(child.stdout)


def cases():
    yield "base", None
    yield "alias", None
    for option in ("fine", "cut", "pair", "omit", "overwrite"):
        for i in range(8):
            yield option, i


def collect(root):
    lib = source("nangate.lib").resolve()
    netlist(root, lib)
    rows = {
        (f"{v}:{i}" if i is not None else v): run(root, lib, v, i) for v, i in cases()
    }
    for precision in ("exact", "coarse"):
        verdicts = script_verdicts(root, lib, rows, precision)
        for k, row in rows.items():
            row[precision + "_score"] = verdicts[k]
    return rows


def expected(variant, pin, coarse):
    # Independent, narrow oracle for the two virtual/physical clock IO sets.
    period = "4.0000" if coarse else "4.000000000"
    exported = [
        f"create_clock -name M -period {period} [get_ports {{clk_i}}]",
        f"create_clock -name V -period {period}",
    ]
    for i in range(8):
        mode = variant if i == pin else None
        for clock in ("M", "V"):
            if (mode, clock) in {("omit", "V"), ("overwrite", "M")}:
                continue
            times = ("0.610040009" if mode == "fine" else "0.610000014", "0.320000023")
            delay = times[int(clock == "V")]
            if coarse:
                delay = f"{float(delay):.4f}"
            for edge in ("fall", "rise"):
                exported.append(
                    f"set_input_delay {delay} -clock [get_clocks {{{clock}}}] -{edge} -max -add_delay {bit(i)}"
                )
    rst = "[get_ports {rst_ni}]"
    if variant == "alias":
        exported.extend(
            [f"set_false_path -{when} -from {rst}" for when in ("setup", "hold")]
        )
    elif variant == "cut":
        exported.append(f"set_false_path -from [list {rst} {bit(pin)}]")
    else:
        exported.append(f"set_false_path -from {rst}")
    if variant == "pair":
        exported.extend(
            [
                f"set_multicycle_path -{phase} -from {bit(pin)} {n}"
                for phase, n in [("hold", 1), ("setup", 2)]
            ]
        )
    return sorted(exported)


def compact(rows):
    from v11.core import sha

    return {
        k: {
            f: (sha(encode(v)) if f in {"exact", "coarse"} else v)
            for f, v in row.items()
        }
        for k, row in rows.items()
    }


def verify(rows):
    require(len(rows) == len(list(cases())))
    baseline = rows["base"]["slack"]
    require(
        len(baseline) == 8 and all(type(x) is float and 3 < x < 3.5 for x in baseline)
    )
    coarse_misses = unchanged = 0
    for variant, i in cases():
        key = variant if i is None else f"{variant}:{i}"
        row = rows[key]
        require(set(row) == {"coarse", "exact", "slack", "exact_score", "coarse_score"})
        for name in ("exact", "coarse"):
            from v11.core import sha

            coarse = name == "coarse"
            require(row[name] == sha(encode(expected(variant, i, coarse))))
            same = i is None or (variant == "fine" and coarse)
            status = [
                "PASS_CHECKED" if same else "DIFF",
                variant in {"pair", "cut"},
                int(variant == "alias"),
            ]
            require(encode(row[name + "_score"]) == encode(status))
            coarse_misses += int(coarse and same and i is not None)
        for j, (old, new) in enumerate(zip(baseline, row["slack"], strict=True)):
            if j != i:
                require(old == new)
            elif variant == "cut":
                require(new is None)
            else:
                delta = {"fine": -0.00004, "pair": 4, "omit": 0, "overwrite": 0.29}[
                    variant
                ]
                require(type(new) is float and abs(new - old - delta) < 1e-6)
        unchanged += int(i is not None and baseline == row["slack"])
    return {
        "trials": len(rows),
        "pins": 8,
        "equivalent": 2,
        "changes": len(rows) - 2,
        "nine_digit_misses": 0,
        "four_digit_misses": coarse_misses,
        "all_pin_slacks_unchanged": unchanged,
        "official_tasks": 0,
    }

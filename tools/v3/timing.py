"""OpenSTA min/max path closure. Solver provides only drive strengths."""

import re, tempfile
from pathlib import Path
from decimal import Decimal
import box

LIB = Path(
    "vault/v3/si/environments/pdk/Nangate45/lib/NangateOpenCellLibrary_typical.lib"
)
PATHS = [(10, 17), (22, 30), (41, 51)]
DRIVES = (1, 2, 4, 8)


def measure(cells, load):
    n = len(cells)
    net = "module top(input a,output z);\nwire x1,x2;\n"
    for i, drive in enumerate(cells):
        a = "a" if not i else f"x{i}"
        z = "z" if i == n - 1 else f"x{i + 1}"
        net += f"BUF_X{drive} U{i}(.A({a}),.Z({z}));\n"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "top.v").write_text(net + "endmodule\n")
        (root / "run.tcl").write_text(f"""read_liberty /liberty.lib
read_verilog /work/top.v
link_design top
set_input_transition 0.025 [get_ports a]
set_load {load} [get_ports z]
set_max_delay 0.200 -from [get_ports a] -to [get_ports z]
set_min_delay 0.020 -from [get_ports a] -to [get_ports z]
report_checks -path_delay min_max -digits 5
exit
""")
        ret = box.run(
            ["sta", "-no_init", "-exit", "run.tcl"],
            root,
            leaf=False,
            mounts=[(LIB, "/liberty.lib")],
        )
    matches = re.findall(r"^\s+([0-9.]+)\s+data arrival time", ret.stdout, re.M)
    if ret.returncode or len(matches) != 2 or "Error:" in ret.stderr:
        raise RuntimeError((ret.stderr, ret.stdout[-220:]))
    return [int(Decimal(v) * 100000) for v in matches]


def bounds(cells, loads):
    pairs = [measure(cells, x) for x in loads]
    return [min(y[0] for y in pairs), max(y[1] for y in pairs)]


TARGETS = [(7450, 9040), (7280, 8930), (7460, 8910)]


def grade(x):
    if (
        type(x) != list
        or len(x) != 3
        or any(
            type(c) != list
            or len(c) != 3
            or any(type(v) != int or v not in DRIVES for v in c)
            for c in x
        )
    ):
        return dict(passed=False, stage="format")
    m = [bounds(c, loads) for c, loads in zip(x, PATHS)]
    slacks = [[lo - a, b - hi] for (lo, hi), (a, b) in zip(m, TARGETS)]
    budget = 28 - sum(map(sum, x))
    return dict(
        passed=min(sum(slacks, []) + [budget]) >= 0,
        arrivals=m,
        slacks=slacks,
        budget_left=budget,
    )


def prompt():
    return dict(
        issue="Size 3 independent paths A, B, C. Each consists of three series buffers. Submit a JSON array of three arrays, one per path in order, each containing three integer drive strengths in input-to-output order. Each cell is BUF_X1, X2, X4 or X8 (submit 1,2,4 or 8). Total sum of drives <=28. No rewiring. OpenSTA Nangate45 typical, 25ps input slew. For each path both loads must meet min (hold proxy) and max (setup proxy) delay. Reported arrivals and required windows are [min,max] in 0.01 ps units. Slacks are [measured_min - required_min, required_max - measured_max], both >=0. Baseline is all X1. You can submit at most 4 full designs, receiving measurements per design, stop on first success. No liberty tables provided.",
        loads_fF=PATHS,
        required=TARGETS,
        baseline=grade([[1] * 3] * 3),
    )

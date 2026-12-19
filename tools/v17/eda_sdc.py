"""Static clock modes and endpoint constraints on a locally wrapped OpenHBM PMU."""

import re
import subprocess
import tempfile
from pathlib import Path

from v11.core import require
from v13.assets import source
from v13.constraint import state
from v15.state import pmu

# Phase-separated clock pulses let the observer identify ancestry at equal periods.
TB = """module tb;
reg clk_i=0, alt_i=0, rst_n=1, valid=0, sel=0;
wire clk = sel ? alt_i : clk_i;
wire [10:0] active;
hbm4_ctrl_pmu dut(.clk_i(clk),.rst_ni(rst_n),.cmd_valid_i(valid),.activity_cnt_o(active));
integer i;
initial begin
  if ($test$plusargs("ALT")) sel=1;
  #1 rst_n=0; #1 rst_n=1; valid=1;
  for(i=0;i<12;i=i+1) begin
    #1 clk_i=1; #1; $display("A %d",active); clk_i=0;
    #1 alt_i=1; #1; $display("B %d",active); alt_i=0;
  end
  $finish;
end
endmodule
"""


def system(root, *cmd):
    p = subprocess.run(
        cmd, check=False, text=True, capture_output=True, cwd=root, timeout=30
    )
    if p.returncode:
        raise RuntimeError((p.stdout + p.stderr)[-1450:])
    return p.stdout + p.stderr


def simulate(root):
    (root / "tb.sv").write_text(TB)
    system(root, "iverilog", "-g2012", "-s", "tb", "-o", "pmu", "pmu.sv", "tb.sv")
    return [
        [
            int(x)
            for x in re.findall(
                r"^[AB]\s+(\d+)", system(root, "vvp", "pmu", mode), re.MULTILINE
            )
        ]
        for mode in ("+NOM", "+ALT")
    ]


def steers(mode):
    parent = ("clk_i", "alt_i")[mode]
    other = ("alt_i", "clk_i")[mode]
    fixed = [
        "create_clock -name A -period 4 [get_ports clk_i]",
        "create_clock -name B -period 4 -waveform {2 3} [get_ports alt_i]",
    ]
    fixed[0] = fixed[0].replace("-period 4", "-period 4 -waveform {0 1}")

    def make(target, how="-divide_by 1"):
        return f"create_generated_clock -name G -source [get_ports {target}] {how} [get_pins sw/Z]"

    for key, src, select in [
        ("right", make(parent), mode),
        ("edge_alias", make(parent, "-edges {1 2 3}"), mode),
        ("wrong_parent", make(other), mode),
        ("invert", make(parent, "-divide_by 1 -invert"), mode),
        ("frozen_other", make(parent), 1 - mode),
        ("unrelated", "create_clock -period 4 -name G [get_pins sw/Z]", mode),
        ("half", make(parent, "-divide_by 2"), mode),
    ]:
        yield key, [*fixed, f"set_case_analysis {select} [get_ports sel_i]", src]


def probe(root, lib, lines, pins=()):
    clock = "G" if not pins else "A"
    script = (
        f"""read_liberty {{{lib}}}
read_verilog mapped.v
link_design hbm4_ctrl_pmu
"""
        + "\n".join(lines)
        + f"""
report_checks -path_delay max
puts "COUNT [llength [all_registers -clock {clock}]] [get_property [get_clocks {clock}] period]"
"""
    )
    if pins:
        for tag, pin in [("whole", "[all_registers -data_pins]"), *pins]:
            for kind in ["min", "max"]:
                script += f'puts "OBS {tag} {kind}"\nreport_checks -digits 5 -path_delay {kind} -from [all_registers -clock_pins] -to {pin}\n'
    (root / "run.tcl").write_text(script + "write_sdc result.sdc\nexit\n")
    log = system(root, "sta", "-no_init", "-exit", "run.tcl")
    if "Error:" in log or "Warning:" in log:
        raise RuntimeError(log[:760])
    n, period = re.search(r"COUNT (\d+) ([\d.]+)", log).groups()
    out = {
        "regs": int(n),
        "period": float(period),
        "sdc": state((root / "result.sdc").read_text()),
    }
    if pins:
        slacks = []
        for part in log.split("OBS ")[1:]:
            v = re.findall(r"(-?\d+\.\d+)\s+slack", part)
            require(len(v) == 1 or "No paths found" in part)
            slacks.append(float(v[0]) if v else None)
        require(len(slacks) == 2 * len(pins) + 2)
        out["slacks"] = slacks
    return out


def campaigns(root, lib):
    pmu(root, lib)
    wave = simulate(root)
    path = root / "mapped.v"
    net = path.read_text()
    cells = {q: c for c, q in re.findall(r"DFFR_X1 (\S+) \([^;]*?\.Q\(([^)]+)\)", net)}
    require(len(cells) == 35 and net.count(".CK(clk_i)") == 35)
    # Replace the direct fanout by one local mode-controlled mux.
    inject = """input alt_i; input sel_i;
    wire switched;
    MUX2_X1 sw (.A(clk_i),.B(alt_i),.S(sel_i),.Z(switched));"""
    wrapped = (
        net.replace("hbm4_ctrl_pmu(clk_i,", "hbm4_ctrl_pmu(alt_i, sel_i, clk_i,")
        .replace("wire clk_i;", "wire clk_i;\n" + inject)
        .replace(".CK(clk_i)", ".CK(switched)")
    )
    path.write_text(wrapped)
    clock = [
        {key: probe(root, lib, lines) for key, lines in steers(mode)}
        for mode in range(2)
    ]
    path.write_text(net)
    return {"counts": wave, "modes": clock}, cells


def variants(cells):
    full = [
        "create_clock -period 4 -name A [get_ports clk_i]",
        "set_false_path -from [get_ports rst_ni]",
        "set_clock_uncertainty -setup 0.125 [get_clocks A]",
        "set_clock_uncertainty -hold 0.035 [get_clocks A]",
    ]
    yield "base", full
    yield "alias", [full[0].replace("period 4", "period 4.000"), *reversed(full[1:])]
    yield (
        "paired_reset",
        [
            full[0],
            *full[2:],
            *[
                full[1].replace(" -from", f" -{when} -from")
                for when in ("setup", "hold")
            ],
        ],
    )
    yield (
        "setup_only_reset",
        [full[0], *full[2:], full[1].replace(" -from", " -setup -from")],
    )
    for name, c in sorted(cells.items()):
        to = f"-to [get_pins {c}/D]"
        setup = f"set_multicycle_path -setup -end 2 {to}"
        hold = f"set_multicycle_path -hold -start 1 {to}"
        for mode, change in [
            ("cut", [f"set_false_path {to}"]),
            ("setup", [setup]),
            ("pair", [setup, hold]),
        ]:
            yield f"{mode}:{name}", [*full, *change]


def execute():
    lib = source("nangate.lib").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        a, cells = campaigns(root, lib)
        pins = [(k, f"[get_pins {c}/D]") for k, c in sorted(cells.items())]
        b = {k: probe(root, lib, lines, pins) for k, lines in variants(cells)}
        return {"B060": a, "B061": {"cells": cells, "trials": b}}


def clock_pass(row, mode):
    """Recognize the two equivalent divide-by-one representations in these controls."""
    parent = ("clk_i", "alt_i")[mode]
    fixed = {
        "create_clock -name A -period 4.0000 -waveform {0.0000 1.0000} [get_ports {clk_i}]",
        "create_clock -name B -period 4.0000 -waveform {2.0000 3.0000} [get_ports {alt_i}]",
        f"set_case_analysis {mode} [get_ports {{sel_i}}]",
    }
    allowed = {
        f"create_generated_clock -name G -source [get_ports {{{parent}}}] {op} [get_pins {{sw/Z}}]"
        for op in ["-divide_by 1", "-edges {1 2 3}"]
    }
    return (
        row["regs"] == 35
        and row["period"] == 4
        and len(row["sdc"]) == 4
        and fixed <= set(row["sdc"])
        and len(allowed & set(row["sdc"])) == 1
    )


def clock_summary(controls):
    require(len(controls["modes"]) == len(controls["counts"]) == 2)
    missed = 0
    for mode, rows in enumerate(controls["modes"]):
        require(
            controls["counts"][mode] == [(tick + 2 - mode) // 2 for tick in range(24)]
        )
        require(set(rows) == dict(steers(mode)).keys())
        for key, row in rows.items():
            ok = clock_pass(row, mode)
            require(ok == (key in {"right", "edge_alias"}))
            missed += int(not ok and row["period"] == 4 and row["regs"] == 35)
    return {
        "static_modes": 2,
        "controls": 14,
        "valid": 4,
        "period_coverage_false_accepts": missed,
        "strict_false_accepts": 0,
    }


def endpoint_summary(bundle, verdicts):
    cells = bundle["cells"]
    rows = bundle["trials"]
    require(
        len(cells) == len(set(cells.values())) == 35
        and verdicts.keys() == rows.keys() == dict(variants(cells)).keys()
    )
    ref = rows["base"]
    require(
        rows["alias"] == ref and len(ref["slacks"]) == 72 and None not in ref["slacks"]
    )
    masked = {m: 0 for m in ("cut", "setup", "pair")}
    for key, row in rows.items():
        ok = key in {"base", "alias", "paired_reset"}
        require(row["regs"] == 35 and row["period"] == 4)
        require(
            verdicts[key]
            == ["PASS_CHECKED" if ok else "DIFF", not ok, int(key == "paired_reset")]
        )
        if ":" not in key:
            require(row["slacks"] == ref["slacks"])
            continue
        change, pin = key.split(":")
        target = sorted(cells).index(pin)
        before = ref["slacks"]
        after = row["slacks"]
        require(len(after) == len(before) and row["sdc"] != ref["sdc"])
        masked[change] += int(before[:2] == after[:2])
        for j, (a, b) in enumerate(zip(before[2:], after[2:], strict=True)):
            if j // 2 != target:
                require(a == b)
            elif change == "cut":
                require(b is None)
            else:
                delta = 4 if j % 2 else (-4 if change == "setup" else 0)
                require(abs(b - a - delta) < 0.00002)
    return {
        "endpoints": 35,
        "checked": len(rows),
        "equivalent": 3,
        "rejected": len(rows) - 3,
        "global_slack_misses": masked,
        "unpaired_reset_missed": 1,
    }

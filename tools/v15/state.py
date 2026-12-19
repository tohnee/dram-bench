"""B060/B061 local extension, evaluate SDC roundtrips on independently synthesized controller blocks."""

import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

from v9.assets import check
from v11.core import encode, output, read, require, sha
from v12.timing_rtl import ARCHIVE, LOCK
from v13.assets import source
from v13.constraint import state
from v14.constraints import netlist


def pmu(root, lib):
    check(ARCHIVE, read(LOCK))
    with tarfile.open(ARCHIVE) as tar:

        def code(part):
            (m,) = [m for m in tar if m.name.endswith("/rtl/hbm4_ctrl_" + part + ".sv")]
            return tar.extractfile(m).read().decode().replace("\r", "")

        pkg = code("pkg")
        use = pkg[
            pkg.index("typedef enum", pkg.index("P10 — PMU")) : pkg.index(
                "} pmu_state_e;"
            )
            + 14
        ]
        params = "\n".join(
            t for t in pkg.splitlines() if "localparam int unsigned Pmu" in t
        )
        text = (
            use
            + "\n"
            + params
            + "\n"
            + code("pmu")
            .replace("import hbm4_ctrl_pkg::*;", "")
            .replace("hbm4_ctrl_pkg::", "")
        )
    (root / "pmu.sv").write_text(text)
    subprocess.run(
        [
            "yosys",
            "-q",
            "-p",
            f'read_verilog -sv pmu.sv; synth -top hbm4_ctrl_pmu -noabc; dfflibmap -liberty "{lib}"; abc -exe yosys-abc -liberty "{lib}"; clean; write_verilog -noattr -noexpr -nodec mapped.v',
        ],
        cwd=root,
        check=True,
        timeout=30,
    )


def rules(pin, out, period):
    start = f"[get_ports {pin}]"
    finish = f"[get_ports {out}]"
    clock = f"create_clock -name C -period {period} [get_ports clk_i]"
    controls = [
        "set_clock_uncertainty -setup 0.13 [get_clocks C]",
        "set_clock_uncertainty -hold 0.05 [get_clocks C]",
        f"set_input_delay -clock C -min 0.2 {start}",
        f"set_input_delay -clock C -max 0.7 {start}",
        "set_output_delay -clock C -min 0.1 [all_outputs]",
        "set_output_delay -clock C -max 0.8 [all_outputs]",
        "set_false_path -from [get_ports rst_ni]",
    ]
    full = [clock, *controls]
    yield "reference", full
    yield "permuted", [clock, *reversed(controls)]
    yield "numeric", [clock.replace(str(period), str(period) + ".000"), *controls]
    yield "period", [clock.replace(str(period), str(period + 1)), *controls]
    for j, name in enumerate(
        ["u_setup", "u_hold", "in_min", "in_max", "out_min", "out_max", "reset"]
    ):
        yield name, full[: j + 1] + full[j + 2 :]
    yield "false_input", [*full, f"set_false_path -from {start}"]
    yield "false_output", [*full, f"set_false_path -to {finish}"]
    yield "multi_setup", [*full, f"set_multicycle_path -setup -end 2 -from {start}"]
    yield (
        "multi_pair",
        [
            *full,
            f"set_multicycle_path -setup -end 2 -from {start}",
            f"set_multicycle_path -hold -start 1 -from {start}",
        ],
    )


def analyze(root, lib, module, pin, out, commands):
    pre = f"read_liberty {{{lib}}}\nread_verilog mapped.v\nlink_design hbm4_ctrl_{module}\n"
    paths = {
        "in": f"-from [get_ports {pin}] -to [all_registers -data_pins]",
        "out": f"-to [get_ports {out}]",
        "reg": "-from [all_registers -clock_pins] -to [all_registers -data_pins]",
    }
    run = ""
    for tag, args in paths.items():
        for kind in ["min", "max"]:
            run += f'puts "PROBE {tag}_{kind}"\nreport_checks -path_delay {kind} -digits 5 {args}\n'

    def once(lines, file):
        (root / "run.tcl").write_text(
            pre + "\n".join(lines) + "\n" + run + f"write_sdc {file}\nexit\n"
        )
        s = subprocess.run(
            ["sta", "-no_init", "-exit", "run.tcl"],
            text=True,
            cwd=root,
            timeout=15,
            capture_output=True,
            check=True,
        )
        if any(t in s.stdout + s.stderr for t in ["Error:", "not found", "unmatched"]):
            raise ValueError((s.stdout + s.stderr)[-450:])
        results = {}
        for chunk in s.stdout.split("PROBE ")[1:]:
            slack = re.findall(r"(-?\d+\.\d+)\s+slack", chunk)
            require(len(slack) == 1 or "No paths found" in chunk)
            results[chunk.split()[0]] = float(slack[0]) if slack else None
        require(len(results) == 6)
        return state((root / file).read_text()), results

    a, b = once(commands, "a.sdc")
    c, d = once(["read_sdc a.sdc"], "b.sdc")
    return {"state": sha(encode(a)), "slack": b, "stable": a == c and b == d}


def replay():
    rows = []
    lib = source("nangate.lib").resolve()
    for module, build, pin, out in [
        ("pmu", pmu, "cmd_valid_i", "throttle_o"),
        ("trefi_ctrl", netlist, "temp_celsius_i*", "trefi_cycles_o*"),
    ]:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            build(path, lib)
            for period in (2, 4):
                ref = None
                for name, commands in rules(pin, out, period):
                    obs = analyze(path, lib, module, pin, out, commands)
                    if ref is None:
                        ref = obs
                        require(all(t is not None for t in ref["slack"].values()))
                    eq = obs["state"] == ref["state"]
                    same = obs["slack"] == ref["slack"]
                    rows.append(
                        {
                            "block": module,
                            "period": period,
                            "case": name,
                            "state_equal": eq,
                            "path_equal": same,
                            **obs,
                        }
                    )
    return {
        "official": False,
        "rows": rows,
        "cases": len(rows),
        "stable": sum(r["stable"] for r in rows),
        "state_changes": sum(not r["state_equal"] for r in rows),
        "undetected_by_slack": sum(
            not r["state_equal"] and r["path_equal"] for r in rows
        ),
        "equal_aliases": sum(
            r["state_equal"] and r["path_equal"] and r["case"] != "reference"
            for r in rows
        ),
    }


if __name__ == "__main__":
    output(replay())

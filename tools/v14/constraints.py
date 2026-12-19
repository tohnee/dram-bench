"""B060/B061 transfer. Path sensitivity on a synthesized OpenHBM refresh scaler."""

import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

from v9.assets import check
from v11.core import output, read, require
from v12.timing_rtl import ARCHIVE, LOCK
from v13.assets import source


def netlist(root, lib):
    check(ARCHIVE, read(LOCK))
    with tarfile.open(ARCHIVE) as z:

        def get(name):
            (member,) = [
                m
                for m in z
                if m.name.endswith("/hw/ip/hbm4_ctrl/rtl/hbm4_ctrl_" + name + ".sv")
            ]
            return z.extractfile(member).read().decode().replace("\r", "")

        pkg = get("pkg")
        rtl = get("trefi_ctrl")
    # Inline only the selected package declarations for the Yosys Verilog frontend.
    block = pkg[
        pkg.index("typedef enum", pkg.index("P5 —")) : pkg.index(
            "localparam int unsigned TEMP_HYST"
        )
    ]
    rtl = block + rtl.replace("import hbm4_ctrl_pkg::*;", "").replace(
        "hbm4_ctrl_pkg::", ""
    )
    (root / "in.sv").write_text(rtl)
    subprocess.run(
        [
            "yosys",
            "-q",
            "-p",
            f'read_verilog -sv in.sv; synth -top hbm4_ctrl_trefi_ctrl -noabc; dfflibmap -liberty "{lib}"; abc -exe yosys-abc -liberty "{lib}"; clean; write_verilog -noattr -noexpr -nodec mapped.v',
        ],
        cwd=root,
        check=True,
        timeout=30,
    )


def slacks(root, lib, period=3, unc=0.15, inp=0.6, out=0.5, extra=""):
    t = f"""read_liberty {{{lib}}}
read_verilog mapped.v
link_design hbm4_ctrl_trefi_ctrl
create_clock -period {period} -name clk [get_ports clk_i]
set_clock_uncertainty -setup {unc} [get_clocks clk]
set_input_delay -max {inp} -clock clk [get_ports temp_celsius_i*]
set_output_delay -max {out} -clock clk [all_outputs]
set_false_path -from [get_ports rst_ni]
{extra}
"""
    paths = {
        "temperature": "-from [get_ports temp_celsius_i*] -to [all_registers -data_pins]",
        "state": "-from [all_registers -clock_pins] -to [all_registers -data_pins]",
        "refresh": "-to [get_ports trefi_cycles_o*]",
        "band": "-to [get_ports temp_band_o*]",
    }
    for name, path in paths.items():
        t += f'puts "MARK {name}"\nreport_checks -path_delay max -digits 5 {path}\n'
    (root / "run.tcl").write_text(t + "exit\n")
    r = subprocess.run(
        ["sta", "-no_init", "-exit", "run.tcl"],
        cwd=root,
        timeout=20,
        text=True,
        capture_output=True,
        check=True,
    )
    if "Error:" in r.stdout + r.stderr:
        raise ValueError(r.stdout + r.stderr)
    result = {}
    for chunk in r.stdout.split("MARK ")[1:]:
        m = re.findall(r"(-?\d+\.\d+)\s+slack", chunk)
        if len(m) != 1 and "No paths found" not in chunk:
            raise ValueError(chunk)
        result[chunk.split()[0]] = float(m[0]) if m else None
    require(set(result) == set(paths))
    return result


def replay():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        lib = source("nangate.lib").resolve()
        netlist(path, lib)
        cases = {
            "base": {},
            "same": {"period": "3.000"},
            "cycle": {"period": 2},
            "skew": {"unc": 0.35},
            "input": {"inp": 1.1},
            "output": {"out": 1},
            "omit_input": {"extra": "set_false_path -from [get_ports temp_celsius_i*]"},
            "omit_refresh": {"extra": "set_false_path -to [get_ports trefi_cycles_o*]"},
            "omit_band": {"extra": "set_false_path -to [get_ports temp_band_o*]"},
            "multi": {
                "extra": "set_multicycle_path -setup 2 -from [get_ports temp_celsius_i*]"
            },
        }
        measures = {n: slacks(path, lib, **cfg) for n, cfg in cases.items()}
        base = measures["base"]
        require(all(t is not None for t in base.values()))
        for name, obs in measures.items():
            for k, v in obs.items():
                if name == {
                    "temperature": "omit_input",
                    "refresh": "omit_refresh",
                    "band": "omit_band",
                }.get(k):
                    require(v is None)
                else:
                    delta = {
                        "cycle": -1,
                        "skew": -0.2,
                        "input": -0.5 * (k == "temperature"),
                        "output": -0.5 * (k in ("refresh", "band")),
                        "multi": 3 * (k == "temperature"),
                    }.get(name, 0)
                    require(v is not None and abs(v - base[k] - delta) < 0.0001)
        return {
            "max_slack_ns": measures,
            "checked_paths": len(cases) * len(base),
            "official": False,
            "designs": 1,
        }


if __name__ == "__main__":
    output(replay())

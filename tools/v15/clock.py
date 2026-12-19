"""Clock coverage versus clock ancestry. Local divider on the source from SDCoder Fig. 2."""

import re
import subprocess
import tempfile
from pathlib import Path

from v11.core import output, require
from v13.assets import source

from v15.plic import files

WRAP = """module top(input clk,rst_b,we,input [4:0] data,output [4:0] result, output reg div);
always @(posedge clk or negedge rst_b)
  if (!rst_b) div <= 0;
  else div <= ~div;
plic_int_kid u(.kid_clk(div),.plicrst_b(rst_b),.busif_we_kid_prio_data(data),.busif_we_kid_prio_x(we),.kid_busif_int_prio_x(result),
.busif_clr_kid_ip_x(1'b0),.busif_set_kid_ip_x(1'b0),.hreg_int_claim_kid_x(1'b0),.hreg_int_complete_kid_x(1'b0),.int_vld_aft_sync_x(1'b0),.pad_plic_int_cfg_x(1'b0));
endmodule"""


def rises(name, text):
    (tag,) = re.findall(r"\$var (?:wire|reg) 1 (\S+) " + name + r" \$end", text)
    return sum(x == "b1 " + tag for x in text.splitlines())


def replay():
    rtl = files()[0].resolve()
    lib = source("nangate.lib").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def run(*cmd):
            p = subprocess.run(
                cmd, text=True, check=True, capture_output=True, cwd=root, timeout=30
            )
            return p.stdout + p.stderr

        (root / "wrapper.v").write_text(WRAP)
        run(
            "yosys",
            "-q",
            "-p",
            f'read_verilog "{rtl}" wrapper.v; prep -top top -flatten; sim -clock clk -resetn rst_b -rstlen 2 -n 42 -vcd wave.vcd; synth -top top -noabc; dfflibmap -liberty "{lib}"; abc -exe yosys-abc -liberty "{lib}"; clean; write_verilog -noattr -noexpr -nodec mapped.v',
        )
        net = (root / "mapped.v").read_text()
        (cell,) = re.findall(r"DFFR_X1 (\S+) \([^;]+?\.Q\(div\)", net)
        wave = (root / "wave.vcd").read_text()
        counts = [rises(s, wave) for s in ("clk", "div")]
        require(counts[0] == counts[1] * 2 and net.count(".CK(div)") == 5)
        trials = {}
        for key, how in [
            ("derived", "-divide_by 2"),
            ("edges", "-edges {1 3 5}"),
            ("quarter", "-divide_by 4"),
            ("independent", ""),
            ("phase", "-edges {2 4 6}"),
        ]:
            definition = (
                "create_generated_clock -name child -source [get_ports clk] " + how
                if how
                else "create_clock -name child -period 8"
            ) + f" [get_pins {cell}/Q]"
            script = f"""read_liberty {{{lib}}}
read_verilog mapped.v
link_design top
create_clock -name parent -period 4 [get_ports clk]
{definition}
report_checks -path_delay max
report_clock_properties
puts "OBS [get_property [get_clocks parent] period] [get_property [get_clocks child] period] [llength [all_registers -clock parent]] [llength [all_registers -clock child]]"
write_sdc obs.sdc
exit
"""
            (root / "run.tcl").write_text(script)
            log = run("sta", "-no_init", "-exit", "run.tcl")
            if "Error:" in log or "Warning:" in log:
                raise ValueError(log[-240:])
            actual = list(map(float, re.search(r"OBS ([\d. ]+)", log)[1].split()))
            export = (root / "obs.sdc").read_text().replace("\\\n", " ")
            (line,) = [
                l
                for l in export.splitlines()
                if "child" in l and l.startswith("create_")
            ]
            clocks = actual == [4, 8, 1, 5]
            derived = line.startswith("create_generated_clock") and "-source" in line
            numbers = re.search(r"-edges\s+\{([\d ]+)\}", line)
            phase = (
                list(map(int, numbers[1].split())) == [1, 3, 5]
                if numbers
                else "-divide_by 2" in line
            )
            trials[key] = {
                "observed": actual,
                "clock_only": clocks,
                "preserves_edges": bool(clocks and derived and phase),
                "export": line,
            }
    return {
        "rtl_rises": counts,
        "sim_rstlen": 2,
        "trials": trials,
        "official": False,
        "wrapper": "local divide by two; only priority register outputs retained",
    }


if __name__ == "__main__":
    output(replay())

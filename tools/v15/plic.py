"""SDCoder Fig. 2 grounded in two public snapshots, not the authors' netlist."""

import itertools
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from v9.assets import check, fetch
from v11.core import encode, output, read, require, sha
from v13.assets import source
from v13.constraint import state
from v13.papers import paper

V = Path("vault/v15")
D = Path("data/v15")
TB = """module tb;
reg clk=0,rst=0,we=0;
reg [4:0] w=0;
wire [4:0] z;
plic_int_kid u(.kid_clk(clk),.plicrst_b(rst),.busif_we_kid_prio_data(w),.busif_we_kid_prio_x(we),.kid_busif_int_prio_x(z),
.busif_clr_kid_ip_x(0),.busif_set_kid_ip_x(0),.hreg_int_claim_kid_x(0),.hreg_int_complete_kid_x(0),.int_vld_aft_sync_x(0),.pad_plic_int_cfg_x(0));
always #4 clk=~clk;
integer i;
initial begin
  @(negedge clk);rst=1;we=1;
  for(i=0;i<8;i=i+1)begin
    w=i%2?0:4;
    @(posedge clk);#1;
    if(z!==w)$fatal;
    $display("%0d %0d",$time,z);
    @(negedge clk);
  end
  $finish;
end
endmodule
"""


def files(download=False):
    src = read(D / "rtl.json")
    for name, info in src.items():
        (fetch if download else check)(V / name, info)
    return [V / k for k in sorted(src)]


def clocks(src, lib, root):
    (root / "tb.v").write_text(TB)

    def run(*args):
        return subprocess.run(
            args, cwd=root, check=True, capture_output=True, text=True, timeout=30
        ).stdout

    run("iverilog", "-g2012", "-s", "tb", "-o", "run", "tb.v", src)
    obs = [
        list(map(int, row.split()))
        for row in run("vvp", "run").splitlines()
        if row[:1].isdigit()
    ]
    require(
        len(obs) == 8
        and all(
            b[0] - a[0] == 8 and b[1] ^ a[1] == 4 for a, b in itertools.pairwise(obs)
        )
    )
    run(
        "yosys",
        "-q",
        "-p",
        f'read_verilog "{src}"; synth -top plic_int_kid -noabc; write_json pre.json; dfflibmap -liberty "{lib}"; abc -exe yosys-abc -liberty "{lib}"; clean; write_verilog -noattr -noexpr -nodec mapped.v',
    )
    rtl = read(root / "pre.json")["modules"]["plic_int_kid"]
    regs = [c for c in rtl["cells"].values() if "DFF" in c["type"]]
    require(
        len(regs) == 8
        and all(c["connections"]["C"] == rtl["ports"]["kid_clk"]["bits"] for c in regs)
    )
    net = (root / "mapped.v").read_text()
    targets = dict(re.findall(r"DFFR_X1 (_\d+_) \([^;]*?\.Q\(([^)]+)\)", net))
    require(len(targets) == 8 and targets["_44_"] == "int_priority[2]")
    return len(regs), targets["_44_"], obs


def programs():
    clock = "create_clock -name main_ck -period 8 [get_ports kid_clk]"
    inp = "[get_ports {busif_* hreg_* int_vld_aft_sync_x pad_plic_int_cfg_x}]"
    rest = [
        "set_case_analysis 1 [get_ports plicrst_b]",
        "set_false_path -from [get_ports plicrst_b]",
        f"set_input_delay -clock main_ck -min 0.59 {inp}",
        f"set_input_delay -clock main_ck -max 3.328 {inp}",
        "set_output_delay -clock main_ck -min 0.956 [all_outputs]",
        "set_output_delay -clock main_ck -max 2.977 [all_outputs]",
        "set_clock_uncertainty -setup 0.197 [get_clocks main_ck]",
    ]
    pair = [
        "set_multicycle_path -setup -end 2 -from [get_cells _44_]",
        "set_multicycle_path -hold -start 1 -from [get_cells _44_]",
    ]
    return {
        "single": [clock, *rest],
        "figure": [clock, *rest, *pair],
        "hold_omitted": [clock, *rest, pair[0]],
        "missing_io": [clock, *rest[:2], rest[-1], *pair],
        "period": [clock.replace("8", "7"), *rest, *pair],
        "wrong_port": [clock.replace("kid_clk", "busif_we_kid_prio_x"), *rest, *pair],
        "alias": [clock, *reversed(rest), *pair],
    }


def measure(root, lib, lines, n):
    t = (
        f"read_liberty {{{lib}}}\nread_verilog mapped.v\nlink_design plic_int_kid\n"
        + "\n".join(lines)
        + """
puts "REACHED [llength [all_registers -clock main_ck]] [llength [all_registers]]"
puts "PERIOD [get_property [get_clocks main_ck] period]"
report_checks -path_delay max -digits 5 -from [get_pins _44_/CK] -to [get_pins _44_/D]
report_checks -path_delay min -digits 5 -from [get_pins _44_/CK] -to [get_pins _44_/D]
write_sdc out.sdc
exit
"""
    )
    (root / "run.tcl").write_text(t)
    a = subprocess.run(
        ["sta", "-no_init", "-exit", "run.tcl"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    log = a.stdout + a.stderr
    if "Error:" in log or "Warning:" in log:
        raise ValueError(log[-460:])
    reach, total = map(int, re.search(r"REACHED (\d+) (\d+)", log).groups())
    period = float(re.search(r"PERIOD ([0-9.]+)", log)[1])
    slack = list(map(float, re.findall(r"(-?[0-9.]+)\s+slack", log)))
    require(total == n and len(slack) == (2 if reach else 0))
    return {
        "covered": reach,
        "period": period,
        "clock_pass": reach == n and period == 8,
        "path_slacks": slack,
        "export": sha(encode(state((root / "out.sdc").read_text()))),
    }


def replay():
    t = paper("B060")
    require(
        all(
            s in t
            for s in [
                "plic_int_kid.v",
                "_44_",
                "0.59",
                "3.328",
                "0.956",
                "2.977",
                "0.197",
                "selected_first",
                "kid_clk",
            ]
        )
    )
    a, b = files()
    require(a.read_bytes().split(b"*/", 1)[1] == b.read_bytes().split(b"*/", 1)[1])
    lib = source("nangate.lib").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        n, net, obs = clocks(a.resolve(), lib, root)
        require(clocks(b.resolve(), lib, root) == (n, net, obs))
        trials = {
            name: measure(root, lib, rules, n) for name, rules in programs().items()
        }
    require(trials["figure"] == trials["alias"])
    require(
        all(
            v["clock_pass"] == (k not in ("period", "wrong_port"))
            for k, v in trials.items()
        )
    )
    return {
        "tasks": 1,
        "copies": 2,
        "registers": n,
        "simulated_tick_value": obs,
        "mapped_q": net,
        "name_in_rtl": "selected_first" in a.read_text(),
        "checks": trials,
        "official": False,
        "exception_authorized": False,
        "scope": "abbreviated paper target and local expansion of omitted port lists, no proof of upstream design identity",
    }


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        files(True)
    else:
        output(replay())

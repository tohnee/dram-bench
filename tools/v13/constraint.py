"""B060/B061. Reconstruct Fig. 2 on a minimal two-path circuit; inspect exported SDC."""

import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from v11.core import output, require

from v13.assets import source

CIRCUIT = """
module witness(input kid_clk,plicrst_b,din,output dout);
 wire x,y,q;
 AND2_X1 u (.A1(plicrst_b), .A2(din), .ZN(x));
 DFF_X1 _44_ (.CK(kid_clk),.D(x),.Q(q));
 DFF_X1 sink (.CK(kid_clk),.D(q),.Q(dout));
endmodule
"""
RULES = """create_clock -name main_ck -period 8 [get_ports kid_clk]
set_case_analysis 1 [get_ports plicrst_b]
set_false_path -from [get_ports plicrst_b]
set_input_delay -clock main_ck -min 0.59 [get_ports din]
set_input_delay -clock main_ck -max 3.328 [get_ports din]
set_output_delay -clock main_ck -min 0.956 [get_ports dout]
set_output_delay -clock main_ck -max 2.977 [get_ports dout]
set_clock_uncertainty -setup 0.197 [get_clocks main_ck]
set_multicycle_path -setup -end 2 -from [get_cells _44_]
set_multicycle_path -hold -start 1 -from [get_cells _44_]
"""


def export_sdc(root, text):
    (root / "d.v").write_text(CIRCUIT)
    (root / "run.tcl").write_text(
        "read_liberty {"
        + str(source("nangate.lib").resolve())
        + "}\nread_verilog d.v\nlink_design witness\n"
        + text
        + "\nwrite_sdc state.sdc\nexit\n"
    )
    a = subprocess.run(
        ["sta", "-no_init", "-exit", "run.tcl"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    require(
        "Error:" not in a.stdout + a.stderr and "not found" not in a.stdout + a.stderr
    )
    return (root / "state.sdc").read_text()


def state(text):
    lines = [
        re.sub(r"\s+", " ", x.strip())
        for x in text.replace("\\\n", " ").splitlines()
        if x.startswith(("set_", "create_"))
    ]
    return sorted(lines)


def replay():
    import pymupdf

    with pymupdf.open(source("B060"), filetype="pdf") as doc:
        excerpt = " ".join(doc[1].get_text().split())
    require(
        all(
            x in excerpt
            for x in [
                "plicrst_b",
                "_44_",
                "3.328",
                "2.977",
                "0.197",
                "main_ck",
                "0.59",
                "0.956",
            ]
        )
    )
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        baseline = state(export_sdc(root, RULES))
        require(
            len(baseline) == 10
            and any("0.5900" in s for s in baseline)
            and any("0.9560" in s for s in baseline)
        )
        for name in ("kid_clk", "_44_", "plicrst_b", "din", "dout"):
            require(any(name in s for s in baseline))
        tests = {
            "omit_" + str(i): RULES.replace(line + "\n", "")
            for i, line in enumerate(RULES.splitlines())
            if i
        }
        tests["wrong_object"] = RULES.replace("_44_", "sink")
        tests["clock"] = RULES.replace("-period 8", "-period 6")
        tests["wrong_uncertainty"] = RULES.replace("0.197", "0.179")
        tests["equivalent_literal"] = RULES.replace("3.328", "3.32800")
        outcomes = {}
        for name, text in tests.items():
            x = state(export_sdc(root, text))
            outcomes[name] = {
                "accepted": x == baseline,
                "missing": len(set(baseline) - set(x)),
                "extra": len(set(x) - set(baseline)),
            }
            require(outcomes[name]["accepted"] == (name == "equivalent_literal"))
    return {
        "shared_example": True,
        "official_tasks": 0,
        "baseline": baseline,
        "probes": outcomes,
    }


if __name__ == "__main__":
    output(replay())

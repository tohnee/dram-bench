"""B035. Load the official Testyard Rocket gate netlist, simulate two-entry RAMs offline."""

import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from v11.core import digest, require

PIN = "802e4c107ce2452e678a4fcdc2efe72531f4d4af59a6b552834376f912a3adca"

# Local zero-delay logic, only the 11 cells used by the selected hierarchy.
# The two local wires allow isolated pin fault injection without changing shared nets.
CELLS = """
module INV_X1(input A,output ZN); assign ZN=~A; endmodule
module INV_X2(input A,output ZN); assign ZN=~A; endmodule
module CLKBUF_X1(input A,output Z); assign Z=A; endmodule
module AND2_X1(input A1,A2,output ZN); assign ZN=A1&A2; endmodule
module NAND2_X1(input A1,A2,output ZN); assign ZN=~(A1&A2); endmodule
module NOR2_X1(input A1,A2,output ZN); assign ZN=~(A1|A2); endmodule
module XNOR2_X1(input A,B,output ZN); assign ZN=~(A^B); endmodule
module XOR2_X1(input A,B,output Z); assign Z=A^B; endmodule
module OAI22_X1(input A1,A2,B1,B2,output ZN); assign ZN=~((A1|A2)&(B1|B2)); endmodule
module OAI22_X2(input A1,A2,B1,B2,output ZN); assign ZN=~((A1|A2)&(B1|B2)); endmodule
module SDFF_X1(input D,SI,SE,CK,output reg Q,output QN);
 wire data_pin = D;
 wire scan_pin = SI;
 always @(posedge CK) Q <= SE ? scan_pin : data_pin;
 assign QN=~Q;
endmodule
"""


def bench(name, width, two, live):
    mask = sum(1 << i for i in live)
    target = min(live, key=lambda i: (abs(i - width // 2), i))
    # Reset by functional writes before each run. Test both addresses, write-disable and scan.
    extra = (
        ".test_si1(si),.test_so1(so),.test_si2(1'b0),.U_dft_tp_sdtc_ip_jtag_TCK(clk),.U_dft_tp_sdtc_ip_test_mode(1'b0)"
        if two
        else ".test_si(si),.test_so(so)"
    )
    return f"""module tb_{name};
localparam W={width};
localparam [W-1:0] MASK={width}'h{mask:x};
reg clk=0, se=0,si=0, we=1, wr=0, rd=0;
reg [W-1:0] value, wanted[0:1];
wire [W-1:0] out;
wire so;
integer i,j, functional, serial;
reg [2*W-1:0] shift;
{name} dut(.R0_addr(rd),.R0_en(1'b1),.R0_clk(clk),.R0_data(out),.W0_clk(clk),
 .W0_en(we),.W0_data(value),.W0_addr(wr),.test_se(se),{extra});
task tick; begin #1;clk=1;#1;clk=0;#1;end endtask
task check_run(input integer mode);
begin
 functional=0;serial=0;we=1;se=0;
 for(i=0;i<12;i=i+1) begin
   wr=i%2;we=i%6<4;value=((i/2+i)%2)?'1:'0;
   tick();
   if(we) wanted[wr]=value;
   if(i>0) for(j=0;j<2;j=j+1) begin rd=j;#1;
     if((out&MASK)!==(wanted[j]&MASK)) functional=1;
   end
 end
 se=1;we=0;shift=0;
 for(i=0;i<4*W;i=i+1) begin
   si=((i%7)==1)||((i%7)==3)||((i%7)==4);
   tick();shift=(shift<<1)|si;
   if(i>=2*W-1 && so!==shift[2*W-1]) serial=1;
 end
 $display("RESULT {name} %0d %0d %0d",mode,functional,serial);
end endtask
initial begin
 check_run(0);
 force dut.Memory_reg_1__{target}_.data_pin=0;check_run(1);
 force dut.Memory_reg_1__{target}_.data_pin=1;check_run(2);
 release dut.Memory_reg_1__{target}_.data_pin;
 force dut.Memory_reg_1__{target}_.scan_pin=0;check_run(3);
 force dut.Memory_reg_1__{target}_.scan_pin=1;check_run(4);
end
endmodule
"""


def chain_length(netlist, two):
    # Require one non-inverted path covering all storage flops in this submodule.
    start = "test_si1" if two else "test_si"
    stop = "test_so1" if two else "test_so"
    cells = re.findall("SDFF_X1 .*?;", netlist, re.DOTALL)
    edges = {}
    for cell in cells:
        pins = dict(re.findall(r"\.(\w+)\(\s*(\w+)\s*\)", cell))
        require(pins["SI"] not in edges)
        edges[pins["SI"]] = pins["Q"]
    n = len(edges)
    while start in edges:
        start = edges.pop(start)
    require(not edges and start == stop and n > 0)
    return n


def replay(path):
    require(digest(path) == PIN)
    with zipfile.ZipFile(path) as z:
        s = z.read("nangate45_Rocket/ChipTop.mapped.v").decode()
        scan = z.read("nangate45_Rocket/ChipTop_report_dft.scandef").decode()
        sdc = z.read("nangate45_Rocket/ChipTop.mapped.sdc").decode()
        protocol = z.read("nangate45_Rocket/ChipTop_test_protocol.spf").decode()
    parts = {
        m.split()[1]: m
        for m in re.findall(r"^module .*?^endmodule", s, re.MULTILINE | re.DOTALL)
    }
    chosen = {k: m for k, m in parts.items() if re.fullmatch(r"ram_2x\d+_test_\d+", k)}
    dependencies = set(
        re.findall(r"\bChipTop_tp_sdtc_7(?:_test_\d+)?", "\n".join(chosen.values()))
    )
    source = [CELLS] + [parts[d] for d in sorted(dependencies)]
    widths = {}
    driven = {}
    for k, m in sorted(chosen.items()):
        width = int(k.split("x")[1].split("_")[0])
        widths[k] = width
        two = "test_si1" in m
        require(chain_length(m, two) == 2 * width)
        live = sorted(set(map(int, re.findall(r"W0_data\[(\d+)\]", m))))
        require(live and max(live) < width)
        driven[k] = live
        source.extend([m, bench(k, width, two, live)])
    require(len(widths) == 28)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "circuit.sv").write_text("\n".join(source))
        subprocess.run(
            ["iverilog", "-g2012", "-o", "simulation", "circuit.sv"],
            cwd=tmp,
            timeout=60,
            check=True,
        )
        log = subprocess.check_output(
            ["vvp", "-n", "simulation"], cwd=tmp, text=True, timeout=60
        )
    records = {}
    for line in log.splitlines():
        marker, k, mode, f, q = line.split()
        require(
            marker == "RESULT"
            and k in widths
            and (k, mode) not in records
            and {f, q} <= set("01")
        )
        records[k, mode] = [int(f), int(q)]
    rows = {}
    for k, width in sorted(widths.items()):
        outcomes = [records[k, str(i)] for i in range(5)]
        require(outcomes[0] == [0, 0])
        rows[k] = {
            "bits": 2 * width,
            "unconnected_W0_bits": sorted(set(range(width)) - set(driven[k])),
            "errors": outcomes,
        }
    faults = [(a, b) for row in rows.values() for a, b in row["errors"][1:]]
    return {
        "archive_design": "Nangate45 Rocket",
        "scope": "two-entry RAM modules; functional and non-inverted local scan, zero delay",
        "sdc": sdc_audit(parts["ChipTop"], sdc),
        "chip_spf_scanlength": int(re.search(r"ScanLength (\d+);", protocol)[1]),
        "chip_scandef_segments": int(re.search(r"SCANCHAINS (\d+)", scan)[1]),
        "module_count": len(rows),
        "driven_data_bits": sum(map(len, driven.values())),
        "distinct_widths": len(set(widths.values())),
        "flops": sum(a["bits"] for a in rows.values()),
        "order": [
            "reference",
            "data_stuck_0",
            "data_stuck_1",
            "scan_stuck_0",
            "scan_stuck_1",
        ],
        "columns": ["functional_error", "serial_error"],
        "modules": rows,
        "injected": len(faults),
        "functional_only": sum(a for a, b in faults),
        "scan_only": sum(b for a, b in faults),
        "combined": sum(a | b for a, b in faults),
        "risk": "not chip-level ATPG, MBIST or a DRAM array",
    }


def top_ports(top):
    directions = {}
    for direction, bus, names in re.findall(
        r"^\s*(input|output)\s+(?:\[(\d+):0\]\s+)?([^;]+);", top, re.MULTILINE
    ):
        for part in names.split(","):
            name = part.strip()
            pins = [f"{name}[{i}]" for i in range(int(bus) + 1)] if bus else [name]
            for pin in pins:
                require(pin not in directions)
                directions[pin] = direction
    return directions


def sdc_audit(top, raw):
    # Read literal names only. Do not execute third-party Tcl.
    ports = top_ports(top)
    commands = raw.replace("\\\n", " ").splitlines()
    group = {l.split()[2]: l for l in commands if l.startswith("group_path -name ")}

    def names(line):
        selected = [
            a or b
            for a, b in re.findall(r"\[get_ports (?:\{(\w+\[\d+\])\}|(\w+))\]", line)
        ]
        require(
            len(selected) == line.count("[get_ports ")
            and len(set(selected)) == len(selected)
        )
        return set(selected)

    feed_in, feed_out = group["FEEDTHROUGH"].split(" -to ")
    inputs = names(group["REGIN"])
    outputs = names(group["REGOUT"])
    require(inputs == names(feed_in) and outputs == names(feed_out))
    require(
        all(ports[i] == "input" for i in inputs)
        and all(ports[i] == "output" for i in outputs)
    )
    require("clock_uncore" in ports and ports["clock_uncore"] == "input")
    mem = {k for k in ports if k.startswith("axi4_mem_")}
    require(mem and mem <= inputs | outputs)

    def detect(source, targets):
        return sorted(
            (mem - {*source, *targets})
            | {k for k in source if ports.get(k) != "input"}
            | {k for k in targets if ports.get(k) != "output"}
        )

    pin = min(mem & inputs)
    q = min(mem & outputs)
    return {
        "scope": "Rocket literal port binding only, no STA or SDCBench score",
        "regin": len(inputs),
        "regout": len(outputs),
        "memory_pins": len(mem),
        "baseline_errors": detect(inputs, outputs),
        "drop": detect(inputs - {pin}, outputs),
        "swap": detect(inputs - {pin} | {q}, outputs - {q} | {pin}),
        "out_of_range": detect(inputs, outputs | {"axi4_mem_0_bits_aw_bits_addr[32]"}),
    }

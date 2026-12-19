"""Pin and temporal checks for the local SDRAM and OpenHBM regression contracts.

Only the checked-in control and checked upstream RTL with explicit, local mutation
operators are executed. Predictions received from candidates are data only.
"""

import random
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from v7 import priority
from v11.core import encode, require, sha
from v15 import rig

FIELDS = (
    "clock_low",
    "clock_high",
    "clock_fall",
    "cke",
    "command",
    "bank",
    "address",
    "read",
    "write",
)
SDRAM_TB = """module checkpins;
reg clk,reset,read,write; reg [23:0] addr; reg [15:0] data_in,sdram_dq;
wire [15:0] data_out,dq_out;wire sdram_clk,sdram_cke,sdram_cs,sdram_ras,sdram_cas,sdram_we;
wire [12:0] sdram_addr;wire [1:0] sdram_ba;
sdram_controller controller(.*);
integer i,file,code;
reg lo,hi;
initial begin
  clk=0; file=$fopen("stim.txt","r");
  for(i=0;i<COUNT;i=i+1) begin
    code=$fscanf(file,"%d %d %d %d %d %d",reset,read,write,data_in,sdram_dq,addr);
    if(code!=6) $fatal;
    #4 lo=sdram_clk; #1 clk=1; #1 hi=sdram_clk; #4 clk=0; #1;
    $display("PIN %b %b %b %b %b %b %h %h %h", lo,hi,sdram_clk,sdram_cke,
      {sdram_cs,sdram_ras,sdram_cas,sdram_we},sdram_ba,sdram_addr,data_out,dq_out);
  end
  $finish;
end
endmodule
"""


def stimuli():
    rng = random.Random(610173)
    seq = []
    for repeat in range(2):

        def add(phase, rd=0, wr=0, addr=0):
            seq.append(
                (
                    int(phase == "reset"),
                    rd,
                    wr,
                    rng.randrange(65536),
                    rng.randrange(65536),
                    addr,
                    phase,
                )
            )

        add("reset")
        # Local contract: ignore requests on each of ten initialization clocks.
        for i in range(10):
            add("idle", 1 - i % 2, i % 2, rng.randrange(1 << 24))
        for bank in range(4):
            for row in (0, 1, 0x1555, 0x0AAA, 0x1FFF):
                for mode in ("write", "read"):
                    address = (rng.randrange(512) << 15) | (bank << 13) | row
                    add("activate", int(mode == "read"), int(mode == "write"), address)
                    add(mode, addr=address)
                    add("return", addr=address)
        for _ in range(1024):
            add("idle", addr=rng.randrange(1 << 24))
        add("refresh")
    return seq


def reference_lines():
    out = []
    rd = wr = 0
    for reset, _, _, data, dq, address, phase in stimuli():
        if reset:
            rd = wr = 0
        if phase == "read":
            rd = dq
        if phase == "write":
            wr = data
        command = {
            "activate": "1110",
            "read": "1010",
            "write": "1011",
            "refresh": "1110",
        }.get(phase, "0000")
        out.append(
            [
                "0",
                "1",
                "0",
                "1",
                command,
                f"{(address >> 13) & 3:02b}",
                f"{address & 8191:04x}",
                f"{rd:04x}",
                f"{wr:04x}",
            ]
        )
    return out


def inspect(lines):
    expected = reference_lines()
    require(len(lines) == len(expected))
    faults = set()
    for seen, truth in zip(lines, expected, strict=True):
        require(len(seen) == len(FIELDS))
        for name, x, y in zip(FIELDS, seen, truth, strict=True):
            if x != y:
                faults.add(name)
    return sorted(faults)


def simulate(folder, top, filenames, stimuli=""):
    subprocess.run(
        ["iverilog", "-g2012", "-s", top, "-o", "sim", *filenames],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=25,
        check=True,
    )
    return subprocess.run(
        ["vvp", "sim"],
        cwd=folder,
        input=stimuli,
        capture_output=True,
        text=True,
        timeout=25,
        check=True,
    ).stdout


def sdram():
    source = priority.cvdp.CONTROL
    seq = stimuli()
    legacy = priority.pinbench()
    lab = (
        SDRAM_TB.replace("COUNT", str(len(seq))),
        "".join(" ".join(map(str, row[:-1])) + "\n" for row in seq),
    )
    trials = {}
    for name, old, new in [
        ("control", "assign sdram_clk=clk;", "assign sdram_clk=clk;"),
        ("low", "assign sdram_clk=clk;", "assign sdram_clk=1'b0;"),
        ("high", "assign sdram_clk=clk;", "assign sdram_clk=1'b1;"),
        ("wrong_bank", "assign sdram_ba=addr[14:13];", "assign sdram_ba=2'b11;"),
        (
            "wrong_address",
            "assign sdram_addr=addr[12:0];",
            "assign sdram_addr=13'h1fff;",
        ),
        ("address_zero", "assign sdram_addr=addr[12:0];", "assign sdram_addr=0;"),
        ("early", "if(age==9)", "if(age==0)"),
        ("one_early", "if(age==9)", "if(age==8)"),
        ("one_late", "if(age==9)", "if(age==10)"),
        ("read_inverted", "data_out<=sdram_dq", "data_out<=~sdram_dq"),
        ("write_inverted", "dq_out<=data_in", "dq_out<=~data_in"),
        ("late_refresh", "if(age==1024)", "if(age==1025)"),
    ]:
        require(source.count(old) == 1)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "dut.sv").write_text(source.replace(old, new))
            observed = []
            for tb, stim in (legacy, lab):
                (d / "tb.sv").write_text(tb)
                (d / "stim.txt").write_text(stim)
                observed.append(simulate(d, "checkpins", ["dut.sv", "tb.sv"]))
            old_result = priority.check_trace(observed[0])
            lines = [
                line.split()[1:]
                for line in observed[1].splitlines()
                if line.startswith("PIN ")
            ]
            trials[name] = {
                "legacy_pass": old_result["passed"],
                "strict_failures": inspect(lines),
                "sha256": sha(encode(lines)),
            }
    return {
        "legacy_ticks": len(priority.pattern()),
        "strict_ticks": len(seq),
        "trials": trials,
        "killed_old": sum(not row["legacy_pass"] for row in trials.values()),
        "killed_strict": sum(bool(row["strict_failures"]) for row in trials.values()),
    }


def expected_pops(ce, ue, pop):
    require(
        all(type(n) == int and 0 <= n < 1 << 20 for n in (ce, ue, pop)) and ce & ue == 0
    )
    queue = []
    out = []
    for t in range(32):
        if (t >= 20 or pop >> t & 1) and queue:
            out.append((t, queue.pop(0)))
        if (ce | ue) >> t & 1:
            require(len(queue) < 8)
            queue.append(t)
    require(not queue)
    return out


def fifo():
    inputs = [p for p in rig.public() if p[0] == 1]
    rows = "".join(" ".join(map(str, p)) + "\n" for p in inputs)
    old = "assign log_ridx  = log_rptr_q[IdxW-1:0];"
    change = "assign log_ridx  = (log_rptr_q == 2) ? 3 : ((log_rptr_q == 3) ? 2 : log_rptr_q[IdxW-1:0]);"
    code = rig.BENCH.read_text()
    old_tb = "if(lv && pop) begin"
    require(code.count(old_tb) == 1)
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        bench = d / "observed.sv"
        bench.write_text(
            code.replace(old_tb, old_tb + ' $display("POP %0d %0d", t, head);')
        )
        compiled = d / "patched"
        with patch.object(rig, "BENCH", bench):
            rig.compile_rig(compiled, True, False)
        src = compiled / "hbm4_ctrl_ras.sv"
        raw = src.read_text()
        require(raw.count(old) == 1)
        outputs = {}
        for name, repl in [("control", old), ("swap", change)]:
            src.write_text(raw.replace(old, repl))
            log = simulate(
                compiled,
                "tb",
                ["hbm4_ctrl_" + part + ".sv" for part in ["pkg", *rig.PATCHES]]
                + [str(bench)],
                rows,
            )
            ordering = []
            pending = []
            good = []
            for line in log.splitlines():
                if line.startswith("POP "):
                    _, t, head = line.split()
                    pending.append((int(t), int(head)))
                elif line.startswith("R "):
                    good.append(not rig.verdict(inputs[len(good)], line))
                    ordering.append(pending)
                    pending = []
            require(len(good) == len(inputs) and not pending)
            correct = [
                ok and actual == expected_pops(*p[1:4])
                for p, ok, actual in zip(inputs, good, ordering, strict=True)
            ]
            outputs[name] = {
                "old": sum(good),
                "strict": sum(correct),
                "total": len(inputs),
                "sha256": sha(encode(ordering)),
            }
        return outputs


def bank_rows():
    # Both outcomes are represented with early and delayed/absent refresh interventions.
    out = []
    for a in (23, 31, 44):
        for delta in (8, 10, 11, 15):
            for write in (0, 1):
                for late in (False, True):
                    c = a + delta
                    f = a + 17
                    for when in (a + (7 if late else 4), c + 5 if late else 160):
                        out.append([0, a, c, when, f, write])
    require(len(set(map(tuple, out))) == len(out))
    return out


def bank():
    rows = bank_rows()
    a = rig.measure(rows)
    b = rig.measure(rows, True)
    require(a == b)
    return {
        "engine_match": True,
        "failed": [r["fail"] for r in a],
        "sha256": sha(encode(a)),
    }


def native():
    return {"sdram": sdram(), "fifo": fifo(), "bank": bank()}

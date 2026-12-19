"""Isolated OpenHBM bank FSM. Measure accepted commands under variable backpressure."""

import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from v9.assets import fetch

from v12.timing import RAM, A, output, probe, require

LOCK = Path("data/v12/timing-openhbm.json")
ARCHIVE = Path("vault/v12/timing/OpenHBM.tgz")
WORK = Path("runs/v12/timing")
TB = """
module tb;
  import hbm4_ctrl_pkg::*;
  logic clk=0, rst=0, req=0;
  logic ready, valid;
  cmd_e cmd;
  parameter integer is_write=0;
  integer cycle=0, accept_cas=0, accept_pre=0;
  wire take=(cmd==PRE)?(cycle>=accept_pre):
            ((cmd==RD || cmd==WR)?(cycle>=accept_cas):1'b1);
  hbm4_ctrl_bank_fsm #(.P_T_RCD(is_write?19:39),.P_T_RAS(57),.P_T_RP(33),.P_T_RC(90)) dut(
    .clk_i(clk),.rst_ni(rst),.req_valid_i(req),.req_row_i(15'd0),.req_col_i(6'd0),
    .req_we_i(is_write!=0),.req_ready_o(ready),.cmd_valid_o(valid),.cmd_o(cmd),
    .cmd_accepted_i(take),.refresh_req_i(1'b0));
  initial begin
    if (!$value$plusargs("cas=%d",accept_cas)) $fatal;
    if (!$value$plusargs("pre=%d",accept_pre)) $fatal;
    #1 clk=1; #1 clk=0; rst=1; req=1;
    for(cycle=0;cycle<160;cycle=cycle+1) begin
      #1;
      if(valid && take) $display("CMD %0d %0d",cycle,cmd);
      if(cycle==0 && !ready) $fatal;
      clk=1; #1 clk=0; req=0;
    end
    $finish;
  end
endmodule
"""


def summarize(rows):
    expected = {
        (op, delay, mode)
        for op in ("RD", "WR")
        for delay in (0, 60, 75)
        for mode in ("free", "guard_minus_one", "guard")
    }
    result = {
        mode: {"n": 0, "native_ready": 0, "analytic_matches_native": 0}
        for mode in ("free", "guard_minus_one", "guard")
    }
    for r in rows:
        k = r["op"], r["accept_cas_from_ck"], r["mode"]
        require(k in expected, "unknown or duplicate trace")
        expected.remove(k)
        a, c, p = r["issue_ticks"]
        require(all(type(n) is int and n >= 0 and n % 2 == 0 for n in (a, c, p)))
        require(a < c < p and c >= 2 * k[1])
        edge = max(a + 116, c + (25 if k[0] == "RD" else 109))
        require(r["edge"] == edge and r["early_ticks"] == max(0, edge - p))
        require(r["ready"] in ("0", "1"))
        entry = result[k[2]]
        entry["n"] += 1
        entry["native_ready"] += int(r["ready"])
        entry["analytic_matches_native"] += int(
            r["ready"] == str(int(p >= edge)) and r["edge_probes"] == "011"
        )
    require(not expected, "omitted traces")
    return result


def run():
    sys.path[:0] = [str(RAM / "python"), str(RAM)]
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    meta = json.loads(LOCK.read_text())
    fetch(ARCHIVE, meta)
    WORK.mkdir(parents=True, exist_ok=True)
    rows = []
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        sources = []
        with tarfile.open(ARCHIVE) as archive:
            for part in ("pkg", "bank_fsm"):
                name = f"hbm4_ctrl_{part}.sv"
                entry = archive.getmember(
                    f"OpenHBM-{meta['revision']}/hw/ip/hbm4_ctrl/rtl/{name}"
                )
                require(entry.isfile() and entry.size < 100000)
                target = root / name
                raw = archive.extractfile(entry).read()
                if part == "bank_fsm":
                    # Icarus 13 cannot elaborate an enum ternary. This hit-only branch is
                    # unreachable in the single-request bench; preserve both binary branches.
                    term = b"cmd_o       = lat_we_d ? WR : RD;"
                    require(raw.count(term) == 1)
                    raw = raw.replace(
                        term, b"if (lat_we_d) cmd_o = WR; else cmd_o = RD;"
                    )
                target.write_bytes(raw)
                sources.append(target)
        bench = root / "tb.sv"
        bench.write_text(TB)
        binary = root / "sim"
        for write in (0, 1):
            subprocess.run(
                [
                    "iverilog",
                    "-g2012",
                    "-s",
                    "tb",
                    f"-Ptb.is_write={write}",
                    "-o",
                    binary,
                    *sources,
                    bench,
                ],
                check=True,
                timeout=20,
            )
            for hold in (0, 60, 75):
                # 1 controller cycle = 2 issue ticks. Cmd spans ACT=3, RD/WR=2, PRE=1.
                # Drive the unguarded waveform; then guard at one CK early and on the first safe CK.
                first = None
                for mode in ("free", "guard_minus_one", "guard"):
                    threshold = {
                        "free": 0,
                        "guard_minus_one": (first or 0) - 1,
                        "guard": first,
                    }[mode]
                    result = subprocess.run(
                        ["vvp", binary, f"+cas={hold}", f"+pre={threshold}"],
                        text=True,
                        capture_output=True,
                        check=True,
                        timeout=20,
                    )
                    trace = []
                    for line in result.stdout.splitlines():
                        if line.startswith("CMD "):
                            _, t, v = line.split()
                            trace.append(
                                (
                                    {1: "ACT", 2: "RD", 3: "WR", 4: "PREpb"}[int(v)],
                                    A,
                                    int(t) * 2,
                                )
                            )
                    require(
                        [s[0] for s in trace]
                        == ["ACT", "WR" if write else "RD", "PREpb"],
                        str(trace),
                    )
                    act, col, pre = [s[2] for s in trace]
                    edge = max(act + 2 * 57 + 2, col + 2 * (54 if write else 12) + 1)
                    if mode == "free":
                        first = (edge + 1) // 2
                    else:
                        require(first == (edge + 1) // 2)
                    dev = DeviceUnderTest(
                        ramulator.dram.HBM4(
                            org_preset="HBM4_32Gb_8Hi", timing_preset="HBM4_8000Mbps"
                        )
                    )
                    bits = probe(
                        dev,
                        "HBM4",
                        trace[:2],
                        "PREpb",
                        A,
                        [pre, edge - 1, edge, edge + 1],
                    )
                    require(bits is not None, "native model rejected ACT or CAS")
                    rows.append(
                        {
                            "op": trace[1][0],
                            "accept_cas_from_ck": hold,
                            "mode": mode,
                            "issue_ticks": [act, col, pre],
                            "edge": edge,
                            "ready": bits[0],
                            "edge_probes": bits[1:],
                            "early_ticks": max(0, edge - pre),
                        }
                    )
    return {
        "compatibility": "Icarus enum ternary to if/else in unused row-hit branch",
        "revision": meta["revision"],
        "unit": "half_CK",
        "profile": "HBM4_32Gb_8Hi/8000",
        "assumptions": "single bank, remapped model timings, no scheduling layer",
        "summary": summarize(rows),
        "rows": rows,
    }


if __name__ == "__main__":
    output(run())

"""Bounded auxiliary waveform for two stalled verifiers. This cannot assign an official pass."""

import argparse
import re
import tempfile
from pathlib import Path

from v20 import native
from v20.source import digest, load, need, save, seal

TB = """`timescale 1ns/1ps
module probe;
  parameter N=6;
  logic clk=0,rst=1,valid=0;
  logic [N-1:0] data=0;
  wire out;
  wire [2*N-1:0] bits;
  integer early=0, late=0;
  reg armed=0;
  manchester_encoder #(.N(N)) dut(
      .clk_in(clk), .rst_in(rst), .enc_valid_in(valid), .enc_data_in(data),
      .enc_valid_out(out), .enc_data_out(bits));
  always #1 clk=~clk;
  always @(posedge out)
    if (armed) late=late+1; else early=early+1;
  initial begin
    #10 rst=0;
    @(posedge clk); valid<=1; data<=33;
    @(posedge clk); valid<=0; armed=1;
    repeat (32) @(posedge clk);
    $display("v21_probe %0d %0d %0d",early,late,out);
    $finish;
  end
endmodule
"""


def check(home):
    results = []
    for version in ("cvdp", "verified"):
        k = version + "/cvdp_copilot_manchester_enc_0005"
        q = load(home / (digest(k) + ".request"))
        r = load(home / (digest(k) + ".response"))
        need(q["id"] == k and r["ticket"] == seal(q) and r["status"] == "ok")
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            w = Path(d).resolve()
            (w / "probe.sv").write_text(TB)
            (w / "dut.sv").write_text(r["text"])
            rc, out = native.run(
                [
                    "iverilog",
                    "-g2012",
                    "-s",
                    "probe",
                    "-o",
                    "prog",
                    "dut.sv",
                    "probe.sv",
                ],
                w,
                30,
                True,
            )
            need(rc == 0, "compile failed")
            rc, out = native.run(["vvp", "prog"], w, 30, True)
            need(rc == 0, "simulation failed")
            (observed,) = re.findall(
                r"^v21_probe (\d+) (\d+) ([01])$", out, re.MULTILINE
            )
            a, b, c = map(int, observed)
            results.append(
                {
                    "id": k,
                    "answer": digest(r["text"]),
                    "before_wait": a,
                    "during_wait": b,
                    "final_valid": c,
                    "log_hash": digest(out),
                }
            )
    return {
        "unit": "bounded auxiliary waveform",
        "cycles": 32,
        "width": 6,
        "probe": digest(TB),
        "rows": results,
        "official_score": None,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("home", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    save(a.output, check(a.home))

"""B006 component replication. Original PULP RTL, local fault model, single INCR beat."""

import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from v11.core import output, require

from v14.inputs import src

HERE = Path(__file__).resolve().parent
MUTATE = """
            for (int j=0;j<16;j++) begin
              if (variant==j+1 && w_req_d.w.strb[j]) begin
                if(j<8) w_req_d.w.data[8*j] = ~w_req_d.w.data[8*j];
                else w_req_d.w.strb[j] = 0;
              end
            end
            if (variant==17 && $countones(w_req_d.w.strb)<8) w_req_d.w.last=0;
"""


def build(path, mutate):
    a, b = [next(path.glob(f"{f}-*")) for f in ("axi", "common_cells")]
    cmd = [
        shutil.which("verilator_bin") or "verilator",
        "--cc",
        "--exe",
        "--build",
        "--top-module",
        "witness",
        "-j",
        "4",
        "-Wno-fatal",
        "-DSYNTHESIS",
        f"-I{a}/include",
        f"-I{b}/include",
        "-y",
        a / "src",
        "-y",
        b / "src",
        b / "src/cc_pkg.sv",
        a / "src/axi_pkg.sv",
    ]
    if mutate:
        rtl = (a / "src/axi_dw_upsizer.sv").read_text()
        clk = "input  logic          clk_i,"
        assign = "w_req_d.w.last    = (w_req_q.burst_len == 0);"
        require(rtl.count(clk) == rtl.count(assign) == 1)
        (path / "instrument.sv").write_text(
            rtl.replace(clk, "input logic [4:0] variant,\n" + clk).replace(
                assign, assign + MUTATE
            )
        )
        cmd += ["-DMUTATED", path / "instrument.sv"]
    dst = path / ("instrument" if mutate else "original")
    subprocess.run(
        cmd + ["--Mdir", dst, HERE / "dwc.sv", HERE / "dwc.cpp"],
        check=True,
        timeout=180,
        stdout=subprocess.DEVNULL,
        cwd=path,
    )
    return dst / "Vwitness"


def check(case, samples):
    upper, mask, stall, data = case
    bits = sum(255 << (8 * i) for i in range(8) if mask >> i & 1)
    m, last, low, high = samples[0]
    return (
        len(samples) == stall + 1
        and len(set(samples)) == 1
        and m == mask << (8 * upper)
        and last == 1
        and ((high if upper else low) ^ data) & bits == 0
    )


def run(binary, variants, cases):
    packet = "".join(f"{v} {u} {m} {t} {d}\n" for v in variants for u, m, t, d in cases)
    res = subprocess.run(
        [binary],
        input=packet,
        text=True,
        stdout=subprocess.PIPE,
        timeout=30,
        check=True,
    ).stdout.split("END\n")
    require(len(res) == len(cases) * len(variants) + 1 and not res[-1])
    it = iter(res)
    out = []
    for v in variants:
        failures = []
        for j, c in enumerate(cases):
            lines = next(it).splitlines()
            require(lines and all(s.startswith("W ") for s in lines))
            if not check(c, [tuple(map(int, s.split()[1:])) for s in lines]):
                failures.append(j)
        out.append(failures)
    return out


def replay():
    cases = [
        (u, m, t, 0x9172B3C4D506FEA8)
        for u in (0, 1)
        for m in [255, 0, 170, 85] + [1 << i for i in range(8)]
        for t in [0, 3]
    ]
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        for name in ["axi", "common_cells"]:
            with tarfile.open(src(name + ".tgz")) as f:
                f.extractall(p, filter="data")
        require(run(build(p, False), [0], cases) == [[]])
        faults = run(build(p, True), range(18), cases)
        require(not faults[0] and all(faults[1:]))
    return {
        "cases": len(cases),
        "golden_pass": len(cases),
        "instrument_pass": len(cases),
        "detected_by_full_low_unstalled": sum(0 in a for a in faults),
        "detected": len(faults) - 1,
        "local_kill_matrix": faults[1:],
        "official": False,
    }


if __name__ == "__main__":
    output(replay())

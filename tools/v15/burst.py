"""B006 component replication. Original PULP RTL, local fault model, multi-beat INCR."""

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
              if ((variant==j+1 || (variant==18 && (j==2 || j==13))) && w_req_d.w.strb[j] && j>=mst_port_offset && j<mst_port_offset+8) begin
                if(j<8) w_req_d.w.data[8*j] = ~w_req_d.w.data[8*j];
                else w_req_d.w.strb[j] = 0;
              end
            end
            if (variant==17 && $countones(w_req_d.w.strb)<16) w_req_d.w.last=0;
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
        cmd + ["--Mdir", dst, HERE / "burst.sv", HERE / "burst.cpp"],
        check=True,
        timeout=180,
        stdout=subprocess.DEVNULL,
        cwd=path,
    )
    return dst / "Vwitness"


def expect(case):
    start, n, mask, _stall = case
    length = (start + n + 1) // 2
    out = [[0, int(i + 1 == length), 0, 0] for i in range(length)]
    for i in range(n):
        group, slot = divmod(start + i, 2)
        out[group][0] |= sum(
            1 << (8 * slot + (bit + i) % 8) for bit in range(8) if mask >> bit & 1
        )
        out[group][slot + 2] = 0x13579BDACE02468F + 0x0808080808080808 * i
    return out


def passed(case, samples):
    ref = expect(case)
    hold = case[-1] + 1
    if len(samples) != len(ref) * hold:
        return False
    for i, row in enumerate(ref):
        part = samples[i * hold : (i + 1) * hold]
        if any(s != part[0] for s in part):
            return False
        strobes, last, low, high = part[0]
        if [strobes, last] != row[:2]:
            return False
        delta = ((row[3] ^ high) << 64) | (row[2] ^ low)
        if any((delta >> (8 * b)) & 255 and (strobes >> b) & 1 for b in range(16)):
            return False
    return True


def replay():
    import itertools

    cases = list(
        itertools.product([0, 1], [2, 3, 8, 15], [3, 0, 255, 85, 1, 128], [0, 3])
    )
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        for name in ["axi", "common_cells"]:
            with tarfile.open(src(name + ".tgz")) as f:
                f.extractall(p, filter="data")

        def matrix(mut):
            exe = build(p, mut)
            variants = range(19 if mut else 1)
            packet = "".join(
                f"{v} {u} {n} {m} {s}\n" for v in variants for u, n, m, s in cases
            )
            lines = subprocess.run(
                [exe],
                input=packet,
                text=True,
                check=True,
                capture_output=True,
                timeout=60,
            ).stdout.split("END\n")
            require(len(lines) == len(variants) * len(cases) + 1 and not lines[-1])
            it = iter(lines)
            return [
                [
                    i
                    for i, c in enumerate(cases)
                    if not passed(
                        c, [list(map(int, l.split())) for l in next(it).splitlines()]
                    )
                ]
                for _ in variants
            ]

        original = matrix(False)
        mutated = matrix(True)
    require(original == [[]] and mutated[0] == [] and all(mutated[1:]))
    require(set(mutated[18]) == set(mutated[3]) | set(mutated[14]))
    repair = {
        "composite_faults": [3, 14],
        "failing_both": len(mutated.pop()),
        "after_fix_3": len(mutated[14]),
        "after_fix_14": len(mutated[3]),
        "after_fix_both": 0,
    }

    def killed(s):
        return sum(bool(set(f) & set(s)) for f in mutated[1:])

    # Train a minimum detection suite on short bursts. Evaluate on longer transfers.
    short = [i for i, c in enumerate(cases) if c[1] == 2 and not c[-1]]
    suite = next(
        g
        for j in range(1, len(short) + 1)
        for g in itertools.combinations(short, j)
        if killed(g) == 17
    )
    long = [
        i
        for i, c in enumerate(cases)
        if c[1] == 15 and c[-1] and (c[0], 2, c[2], 0) in [cases[j] for j in suite]
    ]
    return {
        "official": False,
        "inputs": cases,
        "raw_pass": len(cases),
        "instrumented_pass": len(cases),
        "local_variants": 17,
        "kill": mutated[1:],
        "minimum_short": suite,
        "transfer": long,
        "transfer_detected": killed(long),
        "first_two_bytes_detected": killed([0]),
        "total_simulations": len(cases) * 20,
        "repair": repair,
        "short_plus_partial_transfer": killed(long + [cases.index((0, 15, 3, 3))]),
    }


if __name__ == "__main__":
    output(replay())

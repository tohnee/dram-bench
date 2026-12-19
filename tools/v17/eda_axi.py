"""Public PULP read upsizer. Local mutation and trace comparison only."""

import itertools
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from v11.core import encode, require, sha
from v14.inputs import src

DATA = Path("data/v17").resolve()
FAULTS = {
    "upper_lane": "if(mst_port_offset==8) slv_r_tran[t].data[63]=~r_data[7][7];",
    "drop_id": "slv_r_tran[t].id[1]=0;",
    "swallow_error": "slv_r_tran[t].resp='0;",
    "first_last": "slv_r_tran[t].last=mst_resp.r.last;",
    "tag": "slv_r_tran[t].user='0;",
    "stall_corrupt": "if(!slv_r_ready_tran[t]) slv_r_tran[t].data[0]=~r_data[0][0];",
    "context": "if(t==1 && !idle_read_upsizer[0] && mst_port_offset==8 && r_req_q.burst_len==0) slv_r_tran[t].data='0;",
}


def build(root, inject):
    a, b = [next(root.glob(f"{name}-*")) for name in ("axi", "common_cells")]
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
    if inject:
        rtl = (a / "src/axi_dw_upsizer.sv").read_text()
        anchor = "slv_r_tran[t].data = r_data;"
        clk = "input  logic          clk_i,"
        require(rtl.count(anchor) == rtl.count(clk) == 1)
        extra = "".join(
            f"\n if(variant=={i}) begin {s} end"
            for i, s in enumerate(FAULTS.values(), 1)
        )
        (root / "instrument.sv").write_text(
            rtl.replace(clk, "input logic [4:0] variant,\n" + clk).replace(
                anchor, anchor + extra
            )
        )
        cmd += ["-DMUTATED", root / "instrument.sv"]
    dst = root / ("fault" if inject else "gold")
    p = subprocess.run(
        cmd + ["--Mdir", dst, DATA / "eda_read.sv", DATA / "eda_read.cpp"],
        text=True,
        check=False,
        capture_output=True,
        cwd=root,
        timeout=180,
    )
    if p.returncode:
        raise RuntimeError(p.stderr[-1600:])
    return dst / "Vwitness"


def cases():
    return [
        list(c)
        for c in itertools.product([0, 1], [2, 3, 8, 15], [0, 2], range(4), [0, 1])
    ]


def run(root, inject):
    exe = build(root, inject)
    kinds = ["control", *FAULTS] if inject else ["gold"]
    packet = "".join(
        f"{i} " + " ".join(map(str, c)) + "\n"
        for i in range(len(kinds))
        for c in cases()
    )
    chunks = subprocess.run(
        [exe],
        input=packet,
        text=True,
        capture_output=True,
        check=True,
        timeout=45,
        cwd=root,
    ).stdout.split("END\n")
    require(len(chunks) == len(kinds) * len(cases()) + 1 and not chunks[-1])
    it = iter(chunks)
    return {k: [next(it) for _ in cases()] for k in kinds}


def execute():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for f in ("axi.tgz", "common_cells.tgz"):
            with tarfile.open(src(f)) as tar:
                tar.extractall(root, filter="data")
        return run(root, False) | run(root, True)


def reference(case):
    """Split each external word into valid 8-byte lanes by byte address."""
    u, n, stall, mode, err = case
    count = 2 if mode else 1
    queues = []
    result = []
    for ctx in range(count):
        rid = 2 * ctx + 1
        start = 256 * rid + 8 * (u ^ ctx)
        stop = start + n * 8
        first, last = start // 16, (stop - 1) // 16
        result.append(f"A {rid} {start} 4 {last - first}")
        q = []
        for beat in range(first, last + 1):
            rows = []
            for addr in range(beat * 16, beat * 16 + 16, 8):
                if start <= addr < stop:
                    word = (
                        0x1223445566778899 + ctx * (1 << 60) + (addr - 16 * first) // 8
                    )
                    flag = 2 if err and beat == last else 0
                    payload = f"{rid} {int(addr + 8 == stop)} {flag} {(beat - first + ctx) % 2} {word}"
                    rows += ["R 0 " + payload] * stall + ["R 1 " + payload]
            q.append(rows)
        queues.append(q)
    order = [1, 0] if mode == 2 else list(range(count))
    while any(queues):
        for ctx in order:
            while queues[ctx]:
                result.extend(queues[ctx].pop(0))
                if mode == 3:
                    break
    return result + [f"Z {count} {count} {count}"]


def signature(lines):
    # Compare a weak data-only observer to full observations including stalls.
    weak = [x.split()[-1] for x in lines if x.startswith("R 1 ")]
    return [sha(encode(weak)), sha(encode(lines))]


def capture():
    matrix = execute()
    return {
        key: [signature(s.splitlines()) for s in rows] for key, rows in matrix.items()
    }


def compare(observed):
    from v6.seal import valid

    require(set(observed) == {"gold", "control", *FAULTS})
    ref = [signature(reference(c)) for c in cases()]
    require(observed["gold"] == observed["control"] == ref)
    errors = {}
    for key in FAULTS:
        cells = observed[key]
        require(
            len(cells) == len(ref)
            and all(
                type(r) is list and len(r) == 2 and all(map(valid, r)) for r in cells
            )
        )
        counts = []
        for field in (0, 1):
            hit = [
                i
                for i, (obs, gold) in enumerate(zip(cells, ref, strict=True))
                if obs[field] != gold[field]
            ]
            counts.append(hit)
        require(counts[1] and set(counts[0]) <= set(counts[1]))
        errors[key] = counts
    by_mode = [
        sum(any(cases()[i][3] == m for i in x[1]) for x in errors.values())
        for m in range(4)
    ]
    return {
        "simulations": len(observed) * len(ref),
        "cases": len(ref),
        "weak_kills": sum(bool(y[0]) for y in errors.values()),
        "strict_kills": len(errors),
        "by_mode": by_mode,
        "first_witness": {k: v[1][0] for k, v in errors.items()},
        "detected_cases": {k: list(map(len, v)) for k, v in errors.items()},
    }

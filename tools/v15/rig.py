"""Three local regression tickets on fixed upstream OpenHBM sources. No simulated memory faults."""

import itertools
import math
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from v9.assets import check
from v11.core import output, read, require
from v12.timing_rtl import ARCHIVE, LOCK

BENCH = Path(__file__).with_name("observe.sv").resolve()
GROUPS = ["bank", "fifo", "window"]
PATCHES = {
    "bank_fsm": (
        "if (refr_pending_d && (ras_cnt_q >= P_T_RAS)) begin",
        "if (refr_pending_d && !pend_rd_q && !pend_wr_q && (ras_cnt_q >= P_T_RAS)) begin",
        2,
    ),
    "ras": (
        "if (!log_full) begin",
        "if (!log_full || (log_pop_i && !log_empty)) begin",
        2,
    ),
    "pmu": (
        "active_cnt_q >= PmuCtrW'(PmuThreshold)",
        "active_cnt_q + PmuCtrW'(cmd_valid_i) >= PmuCtrW'(PmuThreshold)",
        1,
    ),
}


def compile_rig(folder, fix, native):
    meta = read(LOCK)
    check(ARCHIVE, meta)
    folder.mkdir()
    sources = []
    with tarfile.open(ARCHIVE) as archive:
        for name in ["pkg", *PATCHES]:
            file = f"hbm4_ctrl_{name}.sv"
            f = archive.extractfile(
                f"OpenHBM-{meta['revision']}/hw/ip/hbm4_ctrl/rtl/{file}"
            )
            raw = f.read()
            if fix and name in PATCHES:
                a, b, n = PATCHES[name]
                require(raw.count(a.encode()) == n)
                raw = raw.replace(a.encode(), b.encode())
            if name == "bank_fsm" and not native:
                term = b"cmd_o       = lat_we_d ? WR : RD;"
                require(raw.count(term) == 1)
                raw = raw.replace(term, b"if (lat_we_d) cmd_o = WR; else cmd_o = RD;")
            src = folder / file
            src.write_bytes(raw)
            sources.append(src)
    if native:
        cmd = [
            shutil.which("verilator_bin") or "verilator",
            "--binary",
            "--timing",
            "--top-module",
            "tb",
            "-j",
            "4",
            "-Wno-fatal",
            "--Mdir",
            folder / "obj",
        ]
        run = [folder / "obj/Vtb"]
    else:
        cmd = ["iverilog", "-g2012", "-s", "tb", "-o", folder / "sim"]
        run = ["vvp", folder / "sim"]
    subprocess.run(
        [*cmd, *sources, BENCH],
        check=True,
        cwd=folder,
        timeout=180,
        stdout=subprocess.DEVNULL,
    )
    return run


def verdict(params, raw):
    kind, a, b, c, d, _e = params
    label, *values = raw.split()
    require(label == "BRP"[kind])
    data = list(map(int, values))
    if kind == 0:
        accepted, act, cas, ref, ack = data
        require(accepted == act == 1 and ref == ack == int(c < 128))
        return int(cas != 1)
    if kind == 1:
        ce, ue, delivered = data
        require(a & b == 0 and ce == a.bit_count() and ue == b.bit_count())
        queue = []
        for t in range(20):
            if c >> t & 1 and queue:
                queue.pop(0)
            if (a | b) >> t & 1:
                require(len(queue) < 8)
                queue.append(t)
        return int(delivered != (a | b))
    require(kind == 2 and math.gcd(d, 1023) == 1 and data in ([0], [1]))
    return int(bool(data[0]) != (a + b >= 768))


def measure(params, native=False):
    require(params and len(set(map(tuple, params))) == len(params))
    stimuli = "".join(" ".join(map(str, p)) + "\n" for p in params)
    raw = []
    with tempfile.TemporaryDirectory() as tmp:
        for patched in (False, True):
            cmd = compile_rig(Path(tmp) / str(int(patched)), patched, native)
            res = subprocess.run(
                cmd,
                input=stimuli,
                capture_output=True,
                text=True,
                timeout=160,
                check=True,
            )
            lines = [s for s in res.stdout.splitlines() if s[:2] in ("R ", "B ", "P ")]
            require(len(lines) == len(params))
            raw.append(lines)
    rows = []
    for p, u, v in zip(params, *raw, strict=True):
        require(not verdict(p, v))
        rows.append(
            {"pins": list(p), "observed": u, "counterfactual": v, "fail": verdict(p, u)}
        )
    return rows


def public():
    samples = [
        [0, a, a + h, a + ref, 25, w]
        for a, h, ref, w in itertools.product(
            [1, 4], [7, 11, 12, 16, 23], [2, 10, 18, 140], [0, 1]
        )
    ]
    samples += [
        [1, 255, 1 << i, 1 << j, 0, 0] for i in range(8, 14) for j in range(6, i + 1)
    ]
    samples += [
        [2, k, b, d, 20, 0]
        for k, b, d in itertools.product([766, 767, 768, 769], [0, 1], [11, 400])
    ]
    return samples


def report():
    params = public()
    rows = measure(params)
    require(measure(params, True) == rows)
    by = {}
    for i, name in enumerate(GROUPS):
        cohort = [r for r in rows if r["pins"][0] == i]
        by[name] = {
            "scenarios": len(cohort),
            "failed": sum(r["fail"] for r in cohort),
            "residual": 0,
        }
    return {
        "families": by,
        "rtl_replays": len(rows) * 4,
        "revision": read(LOCK)["revision"],
        "records": rows,
        "device_failures": None,
        "scope": "isolated functional regression against local contracts only",
    }


if __name__ == "__main__":
    output(report())

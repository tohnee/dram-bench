"""Directly exercise upstream B029 mutations and B033 SDRAM RTL with local scoreboards."""

import subprocess, tempfile, re
from pathlib import Path
from collections import Counter
from v11.core import V, require, read, digest, output


def simulate(root, mode=None):
    width = mode is not None
    flags = [f"-Ptest.MODE={mode}"] if width else []
    parts = ["sdrc_bs_convert.v"] if width else ["wb2sdrc.v", "async_fifo.v"]
    tb = Path(__file__).with_name("width.sv" if width else "bridge.sv")
    with tempfile.TemporaryDirectory() as tmp:
        exe = str(Path(tmp) / "sim")
        p = subprocess.run(
            [
                "iverilog",
                "-g2012",
                "-I",
                str(root),
                "-s",
                "test",
                *flags,
                "-o",
                exe,
                *[str(root / n) for n in parts],
                str(tb),
            ],
            capture_output=True,
            timeout=12,
        )
        if p.returncode:
            return "compile_error"
        v = subprocess.run(
            ["vvp", "-n", exe], cwd=tmp, capture_output=True, text=True, timeout=10
        )
        fail = re.search(r"REJECT (\d+) (\d+)", v.stdout)
        if fail:
            return "watchdog" if fail[1] == "9" else "scoreboard_" + fail[1]
        if "ERROR:" in v.stdout or "error!" in v.stdout.lower():
            return "internal_error"
        if not v.returncode and ("ACCEPT 128" if width else "ACCEPT 64") in v.stdout:
            return "pass"
        raise RuntimeError(v.stdout[-300:])


def replay():
    parent = V / "B029/designs/MEMORY_CORE/sdr_ctrl"
    design = parent / "include"
    haven = V / "haven/hdl/sdram/rtl"
    require(digest(design / "sdrc_bs_convert.v") == digest(haven / "sdrc_bs_convert.v"))
    require(simulate(design) == simulate(haven) == "pass")
    widths = {str(32 >> m): simulate(haven, m) for m in range(3)}
    require(set(widths.values()) == {"pass"})
    mutants = {}
    for item in read(parent / "mutations/mutation_summary.json")["mutants"]:
        if item["applied_to_source_files"] != ["include/wb2sdrc.v"]:
            continue
        key = item["mutant_id"]
        root = parent / "mutations/mutants" / key
        require(digest(root / "wb2sdrc.v") != digest(design / "wb2sdrc.v"))
        mutants[key] = simulate(root)
    return dict(
        B033=dict(
            widths=widths,
            words_per_width=128,
            shared_bridge="pass",
            converter_sha256=digest(haven / "sdrc_bs_convert.v"),
        ),
        B029=dict(
            transactions=64,
            reference="pass",
            mutants=mutants,
            counts=dict(Counter(mutants.values())),
            excluded_nonbridge=3,
        ),
        lineage="OpenCores sdr_ctrl, shared design family including B019",
    )


if __name__ == "__main__":
    output(replay())

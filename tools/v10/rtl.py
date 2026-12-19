"""Pinned VeriBugBench v1.0 SDRAM implementation and original + enhanced testbenches."""

import collections
import concurrent.futures
import re
import subprocess
import tempfile
from pathlib import Path

from v10.core import V, output, require, sha

ROOT = V / "VeriBugBench"
PROJECT = ROOT / "dataset/v1.0/sources/CirFix/sdram_controller"


def simulate(dut, tb):
    with tempfile.TemporaryDirectory() as tmp:
        sim = [
            "iverilog",
            "-g2012",
            "-s",
            "sdram_controller_tb",
            "-o",
            "sim",
            dut.resolve(),
            tb.resolve(),
        ]
        for cmd in [sim, ["vvp", "-n", "sim"]]:
            r = subprocess.run(
                cmd,
                cwd=tmp,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=12,
                check=True,
            )
            require(b"Watchdog" not in r.stdout)
        trace = (Path(tmp) / "output_sdram_controller_tb_t1.txt").read_bytes()
    lines = trace.splitlines()
    require(len(lines) > 100 and lines[0].startswith(b"time,rd_data"))
    return lines


def diff(gold, p):
    if gold == p:
        return "survived"
    # Count a known-bit discrepancy separately from X/Z, time and termination differences.
    for a, b in zip(gold[1:], p[1:]):
        x = a.split(b",")
        y = b.split(b",")
        if x[0] == y[0] and any({i, j} == {b"0", b"1"} for i, j in zip(x[1:], y[1:])):
            return "known"
    return "other"


def replay():
    source = PROJECT / "sdram_controller.v"
    paths = [
        ROOT / p
        for p in re.findall(
            r"^\s*mutant_artifact:\s+(\S+\.v)$",
            (ROOT / "configs/projects/sdram_controller.yaml").read_text(),
            re.M,
        )
    ]
    require(
        len(paths) == len(set(paths)) == 110
        and all(p.is_relative_to(PROJECT / "mantra") for p in paths)
    )
    answer = {}
    for tag in ["original", "enhanced"]:
        tb = PROJECT / (
            "sdram_controller_tb_t1" + ("_enhanced" if tag == "enhanced" else "") + ".v"
        )
        gold = simulate(source, tb)
        require(gold == simulate(source, tb))

        def grade(p):
            try:
                return diff(gold, simulate(p, tb))
            except subprocess.CalledProcessError as e:
                if e.cmd[0] == "iverilog":
                    return "compile_error"
                raise

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            modes = dict(
                zip((p.stem for p in paths), pool.map(grade, paths), strict=True)
            )
        answer[tag] = dict(
            reference_hash=sha(b"\n".join(gold)),
            archived_match=gold == (PROJECT / "oracle.txt").read_bytes().splitlines(),
            trace_samples=len(gold) - 1,
            mutants=collections.Counter(modes.values()),
            by_case=modes,
        )
    pairs = collections.Counter(
        answer["original"]["by_case"][k] + "->" + v
        for k, v in answer["enhanced"]["by_case"].items()
    )
    answer.update(
        matched=pairs,
        mutants=len(paths),
        designs=1,
        scope="Icarus Verilog differential trace, same reference driver",
    )
    return answer


if __name__ == "__main__":
    output(replay())

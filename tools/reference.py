"""Validate trusted upstream golden pairs, never arbitrary submissions."""

import concurrent.futures
import hashlib
import json
import re
import subprocess as sp
import tarfile
import tempfile
from pathlib import Path

from export import root


def run(cmd, d):
    p = sp.run(cmd, cwd=d, capture_output=True, timeout=12)
    return p.returncode, (p.stdout + p.stderr).decode(errors="replace")


def simulate(args):
    name, design, tests = args
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "ref.sv").write_text(design)
        (Path(d) / "dut.sv").write_text(re.sub(r"\bRefModule\b", "TopModule", design))
        (Path(d) / "test.sv").write_text(tests)
        try:
            c, s = run(
                [
                    "iverilog",
                    "-g2012",
                    "-s",
                    "tb",
                    "-o",
                    "build",
                    "test.sv",
                    "ref.sv",
                    "dut.sv",
                ],
                d,
            )
            if c:
                return dict(id=name, status="compile", hint=s[:180])
            c, s = run(["vvp", "build"], d)
            m = re.search(r"Mismatches:\s*(\d+) in (\d+) samples", s)
            if c or not m or not int(m[2]):
                return dict(id=name, status="simulation", hint=s[-160:])
            return dict(
                id=name,
                status="match" if int(m[1]) == 0 else "mismatch",
                samples=int(m[2]),
            )
        except sp.TimeoutExpired:
            return dict(id=name, status="timeout")


def main():
    tar = root / "vendor/ve.tar.gz"
    want = next(
        s
        for s in json.loads((root / "data/sources.lock.json").read_text())
        if s["key"] == "gh/ve"
    )
    if hashlib.sha256(tar.read_bytes()).hexdigest() != want["files"][0]["sha256"]:
        raise ValueError("vendor archive changed")
    with tarfile.open(tar) as t:
        cases = [
            (
                Path(f).name[:-7],
                t.extractfile(f).read().decode(),
                t.extractfile(f[:-7] + "_test.sv").read().decode(),
            )
            for f in sorted(t.getnames())
            if "/dataset_spec-to-rtl/" in f and f.endswith("_ref.sv")
        ]
    if len(cases) != 156:
        raise ValueError("unexpected task set")
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(simulate, cases))
    probes = {}
    for f in ["refresh_credit_manager_ref.sv", "refresh_credit_manager.sv"]:
        with tempfile.TemporaryDirectory() as d:
            r = root / "vendor/refresh"
            c, s = run(
                [
                    "iverilog",
                    "-g2012",
                    "-o",
                    "build",
                    str(r / f),
                    str(r / "public_tb.sv"),
                ],
                d,
            )
            if c:
                raise RuntimeError(s)
            c, s = run(["vvp", "build"], d)
            probes[f] = dict(
                code=c,
                passed=c == 0 and "PASS" in s,
                log=s.replace(str(r) + "/", "")[:180],
            )
    print(
        json.dumps(
            dict(
                type="reference-only",
                version=run(["iverilog", "-V"], root)[1].splitlines()[0],
                commit=want["revision"],
                total=len(rows),
                match=sum(r["status"] == "match" for r in rows),
                refresh=probes,
                rows=rows,
            ),
            indent=1,
        )
    )


if __name__ == "__main__":
    main()

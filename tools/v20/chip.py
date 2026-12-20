"""Invoke upstream ChipBench's CLI, preserving its pass/fail code and test files."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from .source import DATA, V, cv, load, need


def analyzer():
    info = load(DATA / "chip-lock.json")
    f = V / "cb" / info["script"]
    need(cv.sha(f) == info["analyzer"], "ChipBench runner mismatch")
    return f


def score(batch):
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        keys = list(batch)
        need(keys)
        for i, k in enumerate(keys):
            problem = f"Prob{i:04d}"
            folder = root / problem
            folder.mkdir()
            src, log = batch[k]
            stem = folder / (problem + "_sample01")
            stem.with_suffix(".sv").write_text(src)
            Path(str(stem) + "-sv-iv-test.log").write_text(log)
            Path(str(stem) + "-sv-generate.log").write_text("")
        env = {
            "HOME": t,
            "PATH": os.environ["PATH"],
            "PYTHONPATH": str(V / "cbdeps"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
        }
        s = subprocess.run(
            [sys.executable, analyzer(), "-c", "out.csv"],
            cwd=t,
            env=env,
            check=False,
            capture_output=True,
            timeout=120,
            text=True,
        )
        if s.returncode:
            raise ValueError(s.stderr[-400:])
        out = {}
        for line in (root / "out.csv").read_text().splitlines():
            problem, passes, n, _rate, code = line.split(",")
            idx = int(problem[4:])
            need(
                idx < len(keys)
                and keys[idx] not in out
                and n == "1"
                and int(passes) == (code == ".")
            )
            out[keys[idx]] = code
        need(out.keys() == batch.keys())
        return out


def reference(prompt, ref, test):
    """Build only the positive-control DUT. Model submissions never receive these helpers."""
    cand = re.sub(r"\bRefModule\b", "TopModule", ref)
    module = r"(?m)^\s*module\s+(\w+)"
    original = set(re.findall(module, ref))
    for name in sorted(original - {"RefModule"}):
        cand = re.sub(r"\b" + re.escape(name) + r"\b", "cand_" + name, cand)
    extra = []
    for m in re.finditer(r"(?ms)^\s*module\s+(\w+)\b.*?\bendmodule\b", prompt):
        name = m[1]
        if name == "TopModule" or name in original:
            continue
        if re.search(r"\b" + name + r"\b", cand):
            extra.append(m[0])
            original.add(name)
    defines = [
        s
        for s in (prompt + "\n" + test).splitlines()
        if s.lstrip().startswith(chr(96) + "define ")
        and s.lstrip().split()[1] not in ["OK", "INCORRECT"]
    ]
    return "\n".join([*dict.fromkeys(defines), *extra, cand])

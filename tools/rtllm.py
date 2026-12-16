"""Qualify public RTLLM testbenches under Icarus, then freeze the runnable set."""

import functools
import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

import box
from assets import LOCK, valid
from export import root


@functools.cache
def raw():
    f = root / "vendor/rtl.tar.gz"
    if not valid(f, next(r for r in LOCK if r["key"] == "gh/rtl")["files"][0]):
        raise ValueError("RTLLM source mismatch")
    with tarfile.open(f) as z:
        files = {
            m.name: z.extractfile(m).read().decode(errors="replace")
            for m in z
            if m.isfile() and m.name.endswith((".v", ".txt"))
        }
    out = {}
    for p, tb in files.items():
        if not p.endswith("/testbench.v"):
            continue
        folder = p.rsplit("/", 1)[0]
        name = folder.split("/")[-1]
        ref = next(
            (
                x
                for k, x in files.items()
                if k.startswith(folder + "/verified_") and k.endswith(".v")
            ),
            "",
        )
        ref = re.sub(r"\bverified_([A-Za-z0-9_]+)", r"\1", ref)
        out[name] = dict(
            prompt=files.get(folder + "/design_description.txt", "").strip(),
            tb=tb,
            ref=ref,
        )
    return out


def execute(t, src, reference=False):
    if not reference:
        if len(src) > 30000 or re.search(
            r'[\x60$\\"]|\b(bind|force|release|import|export|primitive)\b', src
        ):
            return "unsupported"
    with tempfile.TemporaryDirectory() as d:
        for k, v in [("dut.v", src), ("tb.v", t["tb"])]:
            (Path(d) / k).write_text(v)
        cmd = "cd /tmp && iverilog -g2012 -o sim /work/tb.v /work/dut.v || exit 42; exec vvp -n sim"
        try:
            r = box.run(["sh", "-c", cmd], d, leaf=False, timeout=6)
        except subprocess.TimeoutExpired:
            return "timeout"
        if r.returncode == 42:
            return "compile"
        if r.returncode:
            return "runtime"
        if not re.search(r"Your\s+Design\s+Passed", r.stdout, re.I) or re.search(
            r"\b(?:error|failed|fatal)\b", r.stdout, re.I
        ):
            return "mismatch"
        return "pass"


def controls():
    report = {}
    for k, t in raw().items():
        a = execute(t, t["ref"], True)
        b = execute(t, "module unused(); endmodule")
        report[k] = dict(
            reference=a,
            negative=b,
            qualified=a == "pass" and b != "pass" and bool(t["prompt"]),
        )
    return report


def tasks():
    ctl = json.loads((root / "results/v2/rtllm-controls.json").read_text())
    return [
        dict(
            id=k,
            track="eda",
            family=k,
            group="RTLLM",
            critical=False,
            prompt=t["prompt"]
            + "\nReturn only synthesizable Verilog source. No markdown, directives, strings or system tasks.",
        )
        for k, t in raw().items()
        if ctl[k]["qualified"]
    ]


if __name__ == "__main__":
    print(json.dumps(controls(), indent=1))

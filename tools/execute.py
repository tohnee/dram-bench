"""Local, pre-reviewed regression outputs only. Use an offline disposable VM for untrusted runs."""

import gzip
import hashlib
import json
import os
import re
import resource
import subprocess as sp
import sys
import tarfile
import tempfile
from pathlib import Path

from export import root
from samples import samples


def assets():
    ret = {}
    for name in ["ve", "he"]:
        path = root / "vendor" / (name + ".tar.gz")
        expected = next(
            x
            for x in json.loads((root / "data/sources.lock.json").read_text())
            if x["key"] == "gh/" + name
        )
        assert (
            hashlib.sha256(path.read_bytes()).hexdigest()
            == expected["files"][0]["sha256"]
        )
        with tarfile.open(path) as t:
            if name == "he":
                raw = gzip.decompress(
                    t.extractfile(
                        next(
                            n for n in t.getnames() if n.endswith("HumanEval.jsonl.gz")
                        )
                    ).read()
                )
                for l in raw.splitlines():
                    task = json.loads(l)
                    ret[task["task_id"]] = task
            else:
                for n in t.getnames():
                    if "/dataset_spec-to-rtl/" in n and n.endswith("_test.sv"):
                        ret[Path(n).name[:-8]] = dict(
                            tb=t.extractfile(n).read().decode(),
                            ref=t.extractfile(n[:-8] + "_ref.sv").read().decode(),
                        )
    return ret


def limits():
    for k, v in [
        (resource.RLIMIT_AS, 512 << 20),
        (resource.RLIMIT_CPU, 5),
        (resource.RLIMIT_FSIZE, 16 << 20),
        (resource.RLIMIT_CORE, 0),
    ]:
        resource.setrlimit(k, (v, v))


def extract(output):
    m = re.findall(r"```(?:[A-Za-z0-9_+.-]*)\s*\n(.*?)```", output, re.S)
    return (m[0] if m else output).strip()


def execute(task, src):
    with tempfile.TemporaryDirectory() as d:

        def run(cmd, stdin=""):
            return sp.run(
                cmd,
                cwd=d,
                input=stdin,
                env={"PATH": os.environ["PATH"], "HOME": d, "LANG": "C"},
                text=True,
                timeout=7,
                preexec_fn=limits,
                capture_output=True,
            )

        if "entry_point" in task:
            p = run(
                [sys.executable, "-IS", str(root / "tools/python_child.py")],
                json.dumps(
                    dict(code=src, test=task["test"], entry=task["entry_point"])
                ),
            )
            if p.returncode == 99:
                raise RuntimeError("Linux syscall isolation unavailable")
            return {
                0: "pass",
                1: "test_failure",
                2: "syntax",
                3: "unsupported",
                -9: "resource_limit",
            }.get(p.returncode, "runtime")
        code = re.sub(r"//[^\n]*|/\*.*?\*/", "", src, flags=re.S)
        if (
            len(src) > 24000
            or re.search(
                r'[`$\\"]|\b(?:bind|import|export|force|release|primitive|tb|RefModule|stimulus_gen)\b',
                code,
            )
            or not re.fullmatch(r"\s*module\s+TopModule\b.*?\bendmodule\s*", code, re.S)
            or len(re.findall(r"\bmodule\b", code)) != 1
            or any(z in src for z in ["`", "$", "\\", '"'])
        ):
            return "unsupported"
        for name, txt in [("ref", task["ref"]), ("test", task["tb"]), ("dut", code)]:
            (Path(d) / (name + ".sv")).write_text(txt)
        c = run(
            [
                "iverilog",
                "-g2012",
                "-s",
                "tb",
                "-o",
                "sim",
                "test.sv",
                "ref.sv",
                "dut.sv",
            ]
        )
        if c.returncode:
            return "compile"
        sim = run(["vvp", "sim"])
        m = re.search("Mismatches: +([0-9]+) in ([0-9]+) samples", sim.stdout)
        if sim.returncode or not m or not int(m[2]):
            return "simulation"
        return "pass" if m[1] == "0" else "mismatch"


def classify(task, r):
    if r.get("error"):
        return "service_error"
    if r.get("finish") in (
        "length",
        "max_tokens",
        "MAX_TOKENS",
        "max_output_tokens",
        "incomplete",
    ):
        return "truncated"
    if r.get("finish") not in (
        "stop",
        "completed",
        "end_turn",
        "STOP",
        "stop_sequence",
    ):
        return "nonstop"
    if not r.get("output"):
        return "empty"
    try:
        return execute(task, extract(r["output"]))
    except sp.TimeoutExpired:
        return "timeout"


def controls():
    src = assets()
    record = {}
    for item in samples():
        t = src[item["id"]]
        py = "prompt" in t
        gold = (
            t["prompt"] + t["canonical_solution"]
            if py
            else re.sub(r"\bRefModule\b", "TopModule", t["ref"])
        )
        bad = (
            "def " + t["entry_point"] + "(*args):return None"
            if py
            else "module TopModule(); endmodule"
        )
        record[item["id"]] = [execute(t, gold), execute(t, bad)]
    return record


if __name__ == "__main__":
    print(json.dumps(controls(), indent=1))

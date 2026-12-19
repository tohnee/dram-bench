"""B034. Audit real corrected RTL at scalar test muxes; explicit structural exclusions."""

import collections
import concurrent.futures
import re
import subprocess
import tempfile
from pathlib import Path

from v10.core import V, output, read, require

ROOT = V / "VeriRAG/Dataset/VeriDFT"
PAT = re.compile(r"\bassign\s+(\w+)\s*=\s*test_i\s*\?\s*(\w+)\s*:\s*(\w+)\s*;")


def check(modules, match):
    target, scan, normal = match
    results = []
    for m in modules.values():
        nets = m["netnames"]
        if not {target, scan, normal, "test_i"} <= nets.keys():
            continue
        y, b, a, s = [nets[n]["bits"] for n in (target, scan, normal, "test_i")]
        if (
            not all(len(i) == 1 and type(i[0]) == int for i in (a, b, s, y))
            or len(set(a + b + s + y)) != 4
        ):
            continue
        if m["ports"].get("test_i", {}).get("direction") != "input":
            continue
        # Independent Yosys representation of the selector and both arms.
        muxes = [
            o["connections"]
            for o in m["cells"].values()
            if o["type"] == "$mux" and o["connections"].get("Y") == y
        ]
        results.append(muxes == [dict(A=a, B=b, S=s, Y=y)])
    return len(results) == 1 and results[0]


def validate(src):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "design.v").write_text(src)
        proc = subprocess.run(
            [
                "yosys",
                "-q",
                "-p",
                "read_verilog -sv design.v; proc; write_json net.json",
            ],
            cwd=tmp,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=20,
        )
        if proc.returncode:
            return None
        return read(path / "net.json")["modules"]


def case(f):
    key = f.stem
    raw = (ROOT / "All_Answer_Code" / (key + "_ans.v")).read_text(errors="strict")
    s = re.sub(r"//[^\n]*|/\*.*?\*/", "", raw, flags=re.S)
    rules = PAT.findall(s)
    if not rules:
        return dict(status="out_of_scope")
    net = validate(raw)
    if net is None:
        return dict(status="elaboration_failed")
    if not all(check(net, m) for m in rules):
        return dict(status="unresolved")
    # Re-elaborate after swapping the test and functional arms. One negative per design.
    altered, changed = PAT.subn(r"assign \1 = test_i ? \3 : \2;", raw)
    require(changed >= len(rules))
    mutant = validate(altered)
    if mutant is None:
        return dict(status="mutation_failed")
    kills = sum(not check(mutant, r) for r in rules)
    return dict(
        status="compared",
        muxes=len(rules),
        changed=kills,
        all_killed=kills == len(rules),
    )


def replay():
    files = sorted((ROOT / "Use_for_Testing").glob("*.json"))
    require(len(files) == 317)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        result = {f.stem: s for f, s in zip(files, pool.map(case, files), strict=True)}
    good = [s for s in result.values() if s["status"] == "compared"]
    return dict(
        test_designs=len(files),
        status=collections.Counter(r["status"] for r in result.values()),
        verified_muxes=sum(r["muxes"] for r in good),
        rejected_swaps=sum(r["changed"] for r in good),
        rejected_files=sum(r["changed"] > 0 for r in good),
        detail=result,
    )


if __name__ == "__main__":
    output(replay())

"""Replay historical public LiteDRAM changes in an isolated copy."""

from pathlib import Path
import json, hashlib, tarfile, shutil, sys, tempfile, subprocess, re
import box

D = Path("vault/v6")
ROOT = Path("data/v6/litedram.json")
MODULES = {
    481: "init",
    475: "axi",
    491: "multiplexer",
    455: "command_chooser",
    460: "gensdrphy",
    446: "refresh",
}

CASES = {
    481: [
        "TestInit.test_ddr4_tccd_l",
        "TestInit.test_ddr4_write_recovery",
        "TestInit.test_ddr3_dll_off",
    ],
    475: [
        "TestAXI.test_axi2native_rmw_burst_up_converted",
        "TestAXI.test_axi2native_rmw_burst_same_width",
    ],
    491: [
        "TestMultiplexer.test_fsm_write_to_read_latency",
        "TestMultiplexer.test_fsm_write_to_read_latency_no_tccd",
    ],
    455: ["TestCommandChooser"],
    460: ["TestGENSDRPHY.test_half_rate_read_cl"],
    446: ["TestRefresh"],
}

ISSUES = {
    481: "Fast DDR4 configurations sometimes violate column spacing after initialization. Program MR6 A12..10 as max(4, module cycle floor, ceil(module ns / rounded DRAM period in ps))-4, preserve unrelated fields and controller units. Support multiple phase ratios.",
    475: "Partial burst writes through a width converter can hang or corrupt unaffected bytes. Restore bounded completion and preserve ordinary same-width behavior.",
    491: "A write followed by reads can resume too early. Respect write latency plus configured write-to-read delay with and without column spacing configured.",
    455: "When requests compete and some are ineligible, an accepted command may belong to the wrong requester. Repair eligibility and arbitration across read/write modes.",
    460: "Half-rate SDR at CAS latency 3 returns mispaired data. Restore phase order and valid alignment.",
    446: "A periodic ZQ calibration can disappear while refresh is busy. Keep pending maintenance until serviced.",
}
NEXT = "Preserve the fix and add public litedram.column_guard(mr6, phases, spacing) returning (decoded DDR4 MR6 column cycles, spare DRAM clocks before the next controller column slot). Reject bool/non-integer, non-16-bit register, reserved codes 5..7, phases outside 1,2,4,8, nonpositive spacing or negative spare with ValueError. Ignore unrelated MR fields."
FEATURE = """
def column_guard(mr6, phases, spacing):
    if any(type(v) is not int for v in (mr6, phases, spacing)) or not 0 <= mr6 < 65536 or phases not in (1,2,4,8):
        raise ValueError
    clocks = 4 + ((mr6 >> 10) & 7)
    spare = phases*spacing-clocks
    if clocks>8 or spare < 0:
        raise ValueError
    return clocks, spare
"""
TEST = """
import unittest
from litedram import column_guard
class Guard(unittest.TestCase):
 def test_margin(self):
    for c in range(8):
     for p in (1,2,4,8):
      for s in range(1,11):
       v=(c<<10)|0xe103
       if c>4 or p*s<c+4:self.assertRaises(ValueError,column_guard,v,p,s)
       else:self.assertEqual(column_guard(v,p,s),(c+4,p*s-c-4))
 def test_invalid(self):
    for a in [(True,4,4),(0,True,10),(0,8,True),(0,8,1.0),(-1,8,4),(65536,4,4),(0,3,9),(0,4,0)]:
     self.assertRaises(ValueError,column_guard,*a)
"""


def source(n, k):
    row = json.loads(ROOT.read_text())[str(n)]
    f = D / f"pr{n}{k}.tgz"
    if hashlib.sha256(f.read_bytes()).hexdigest() != row[k + "_sha256"]:
        raise ValueError("snapshot")
    dst = D / (str(n) + k) / ("litedram-" + row[k])
    if dst.exists():
        with tarfile.open(f) as z:
            expected = {
                m.name.split("/", 1)[1]: hashlib.sha256(
                    z.extractfile(m).read()
                ).digest()
                for m in z
                if m.isfile() and m.name.split("/")[1] in ("litedram", "test")
            }
        actual = {
            str(p.relative_to(dst)): hashlib.sha256(p.read_bytes()).digest()
            for sub in ("litedram", "test")
            for p in (dst / sub).rglob("*")
            if p.is_file()
        }
        if actual != expected:
            raise ValueError("extracted snapshot drift")
    return dst


def fetch():
    D.mkdir(exist_ok=True, parents=True)
    for n, row in json.loads(ROOT.read_text()).items():
        for k in ("base", "final"):
            f = D / f"pr{n}{k}.tgz"
            if not f.exists():
                subprocess.run(
                    [
                        "curl",
                        "-fsSL",
                        "--retry",
                        "3",
                        "https://codeload.github.com/enjoy-digital/litedram/tar.gz/"
                        + row[k],
                        "-o",
                        str(f),
                    ],
                    check=True,
                )
            dst = source(n, k)
            if not dst.exists():
                with tarfile.open(f) as z:
                    z.extractall(dst.parent, filter="data")


def export(n, out):
    out.mkdir()
    shutil.copytree(source(n, "base") / "litedram", out / "litedram")
    (out / "TASK.md").write_text(ISSUES[n])


def grade(n, out, stage=1):
    if stage not in (1, 2) or (stage == 2 and n != 481):
        raise ValueError("stage")
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        a = out / "litedram"
        if (
            a.is_symlink()
            or not a.is_dir()
            or any(
                x.is_symlink() or not (x.is_dir() or x.is_file()) for x in a.rglob("*")
            )
            or sum(x.stat().st_size for x in a.rglob("*")) > 8000000
        ):
            raise ValueError("submission")
        shutil.copytree(
            a, root / "litedram", ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
        shutil.copytree(source(n, "final") / "test", root / "test")
        tests = ["test.test_" + MODULES[n] + "." + test for test in CASES[n]]
        if stage == 2:
            (root / "test/guard.py").write_text(TEST)
            tests += ["test.guard"]
        p = box.run(
            [
                "/usr/bin/env",
                "PYTHONPATH=/work:/extra",
                "python3",
                "-m",
                "unittest",
                "-v",
                *tests,
            ],
            root,
            timeout=95,
            leaf=False,
            mounts=[(D / "rdlib", "/extra")],
        )
        m = re.search(r"Ran (\d+) tests? in", p.stderr)
        if not m or p.returncode not in (0, 1):
            raise RuntimeError(p.stderr[-300:])
        return dict(
            passed=p.returncode == 0 and p.stderr.strip().endswith("OK"),
            tests=int(m[1]),
            failures=p.stderr.count("FAIL: "),
            errors=p.stderr.count("ERROR: "),
        )


def run():
    rows = {}
    for n in CASES:
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "work"
            export(n, out)
            row = {"before": grade(n, out)}
            paths = {
                491: ["core/multiplexer.py"],
                455: ["core/multiplexer.py"],
                446: ["core/refresher.py"],
            }.get(n, json.loads(ROOT.read_text())[str(n)]["changed"])
            for f in paths:
                shutil.copyfile(
                    source(n, "final") / "litedram" / f, out / "litedram" / f
                )
            row.update(files=paths, after=grade(n, out))
            if n == 481:
                row["before_feature"] = grade(n, out, 2)
                with (out / "litedram/__init__.py").open("a") as f:
                    f.write(FEATURE)
                row["after_feature"] = grade(n, out, 2)
            print(n, row, flush=True)
            rows[str(n)] = row
    return rows


if __name__ == "__main__":
    if sys.argv[1:] == ["fetch"]:
        fetch()
    elif len(sys.argv) == 1:
        Path("results/v6/repo.json").write_text(json.dumps(run(), indent=2) + "\n")
    elif sys.argv[1] == "export":
        export(int(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "grade":
        print(grade(int(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])))
    elif sys.argv[1] == "next" and grade(481, Path(sys.argv[2]))["passed"]:
        print(NEXT)
    else:
        raise ValueError("invalid action or incomplete first stage")

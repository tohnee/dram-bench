"""Optional isolated compatibility replay. Pass a temporary interpreter and LiteX tarball."""

import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
from pathlib import Path

from v6 import rd
from v11.core import digest, output, require

REV = "0795032fce382837c6c8b27ab08e0ea2bf26ecea"
SHA = "e21948bfaf12fc580e478cdfcca1f5d922a71615583a1eb138a15b1f4084bfdc"
# Restore variable-name introspection only, in the child. No edits to DUT or tests.
RUNNER = """import litex
import dis, functools, unittest
import migen.fhdl.tracer as tracer

@functools.cache
def ops(code):
    return tuple(dis.get_instructions(code))

def target(frame):
    for i in ops(frame.f_code):
        if i.offset<=frame.f_lasti:continue
        if i.opname in {"STORE_NAME","STORE_ATTR","STORE_FAST","STORE_DEREF"}:
            return i.argval
        if i.opname not in {"LOAD_FAST","LOAD_ATTR","LOAD_DEREF","LOAD_GLOBAL","BUILD_LIST","COPY","LOAD_NAME","LOAD_FAST_CHECK","SWAP"}:break
    return None
tracer.get_var_name=target
unittest.main(module=None,verbosity=2)
"""


def replay(interpreter, archive):
    require(digest(archive) == SHA)
    rows = {}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        with tarfile.open(archive) as z:
            require(z.pax_headers.get("comment") == REV)
            z.extractall(root, filter="data")
        [src] = root.glob("litex-*")
        for n in (460, 481):
            folder = root / str(n)
            for f in ("test", "litedram"):
                shutil.copytree(rd.source(n, "final") / f, folder / f)
            env = {
                "HOME": temp,
                "PYTHONHASHSEED": "0",
                "PATH": os.environ["PATH"],
                "PYTHONPATH": os.pathsep.join(
                    [str(src), sysconfig.get_path("purelib")]
                ),
            }
            p = subprocess.run(
                [interpreter, "-B", "-c", RUNNER, "test.test_" + rd.MODULES[n]],
                check=False,
                cwd=folder,
                env=env,
                capture_output=True,
                text=True,
                timeout=90,
            )
            count = re.search(r"Ran (\d+) tests? in", p.stderr)
            if not count:
                raise RuntimeError(p.stderr[-900:])
            rows[str(n)] = {
                "tests": int(count[1]),
                "passed": p.returncode == 0 and p.stderr.rstrip().endswith("OK"),
                "issues": sorted(
                    re.findall(r"^(?:FAIL|ERROR): (\w+)", p.stderr, re.MULTILINE)
                ),
                "skipped": p.stderr.count(" ... skipped "),
            }
            if not rows[str(n)]["passed"]:
                print(p.stderr[-850:], file=sys.stderr)
    return {
        "litex": REV,
        "archive": digest(archive),
        "versions": sys.version.split()[0],
        "modules": rows,
        "new_events": 0,
    }


if __name__ == "__main__":
    result = replay(sys.argv[1], Path(sys.argv[2]))
    output(result)
    require(all(m["passed"] for m in result["modules"].values()))

"""Read-only native runtime. Build the upstream harness separately first."""

import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import box

HARNESS = """
import json, os, sys, subprocess, pathlib
os.chdir('/work')
os.environ.update(PYTHONPATH='/work:/work/python:/deps')
for argv in [['-m','pytest','-p','no:cacheprovider','-q','tests/device_timings','--junitxml=/tmp/r.xml'],
             ['/probe.py','/tmp','/tmp/r.xml']]:
    subprocess.run([sys.executable]+argv,stdout=sys.stderr,check=True)
print(json.dumps([pathlib.Path('/tmp/ramulator.'+s).read_text() for s in ('csv','json')]))
"""


def replay():
    base = Path("vault/v5").resolve()
    os.environ["BENCH_DEPS"] = str(base / "rpy")
    os.environ["BENCH_EDA"] = "/usr"
    python = Path(sys.executable).resolve()
    root = Path(sys.base_prefix).resolve()
    mounts = [(root, str(root))] if root != Path("/usr") else []
    mounts.append(("tools/v5/ram_probe.py", "/probe.py"))
    p = box.run(
        ["/usr/bin/env", "LD_LIBRARY_PATH=/work", str(python), "-c", HARNESS],
        base / "ram",
        mounts=mounts,
        timeout=90,
        leaf=False,
    )
    if p.returncode:
        raise RuntimeError(p.stderr[-1200:])
    for suffix, raw in zip(("csv", "json"), json.loads(p.stdout), strict=True):
        f = Path("results/v5/ramulator." + suffix)
        if f.read_text() != raw:
            raise ValueError("native replay drift: " + str(f))
        print(f, hashlib.sha256(raw.encode()).hexdigest())


if __name__ == "__main__":
    replay()

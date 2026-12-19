"""Seal randomized traffic blocks on this machine. No elevated privileges or system changes."""

import os
import random
import secrets
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from v6.seal import private
from v8.blind import exclusive
from v8.evidence import lock_files
from v11.core import digest, encode, require

C = Path("tools/v14/traffic.c")
SIZES = (16, 32, 64)
STRIDES = (1, 2, 4, 8)
LOADS = (2, 3, 4)
SLOWDOWN = (1.05, 1.20, 1.40, 1.65, 2.00)
N = 60


def schedule(seed):
    r = random.Random(seed)
    plan = []
    for stride in STRIDES:
        for size in SIZES:
            for i, ratio in enumerate(SLOWDOWN):
                plan.append((size, stride, r.choice(LOADS), ratio))
    r.shuffle(plan)
    for size, stride, load, ratio in plan:
        levels = [0] * 3 + [1] * 3 + [load] * 5
        r.shuffle(levels)
        yield dict(
            mib=size,
            stride=stride,
            workers=load,
            ratio=ratio,
            runs=[[k, r.randint(1, 2**31 - 1)] for k in levels],
        )


def capture(root):
    require(root.is_dir() and not root.stat().st_mode & 0o077)
    with TemporaryDirectory() as temp:
        exe = Path(temp) / "traffic"
        cmd = ["cc", "-O2", "-std=c11", "-Wall", "-Werror", "-pthread", C, "-o", exe]
        subprocess.run(cmd, check=True)
        items = list(schedule(secrets.token_bytes(32)))
        start = time.time_ns()
        for k, row in enumerate(items):
            inp = "".join(
                f"{row['mib']} {row['stride']} {load} {seed}\n"
                for load, seed in row["runs"]
            )
            observed = subprocess.run(
                [exe], check=True, text=True, input=inp, capture_output=True, timeout=40
            )
            logs = [
                list(map(int, line.split())) for line in observed.stdout.splitlines()
            ]
            require(
                len(logs) == 11
                and all(len(a) == 3 and a[0] > 0 and min(a) >= 0 for a in logs)
            )
            row["observed"] = logs
            if k % 10 == 9:
                print("captured", k + 1, flush=True)
        result = dict(
            compiler=subprocess.check_output(
                ["cc", "--version"], text=True
            ).splitlines()[0],
            start=start,
            end=time.time_ns(),
            source=digest(C),
            executable=digest(exe),
            runner=digest(Path("tools/v14/capture.py")),
        )
    for name, block in [("traffic", items[:48]), ("unused", items[48:])]:
        result[name] = lock_files(
            {"rows.json": encode(block)}, root / (name + ".bin"), root / (name + ".key")
        )
    exclusive(root / "capture.json", encode(result))


if __name__ == "__main__":
    os.umask(0o077)
    capture(private(sys.argv[1]))

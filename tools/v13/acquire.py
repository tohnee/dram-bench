"""Capture all counterfactuals on one host. Keep the observations outside Git."""

import os
import random
import secrets
import subprocess
import sys
import time
from pathlib import Path
from statistics import median

from v6.seal import private
from v8.blind import exclusive
from v8.evidence import lock_files
from v11.core import digest, encode, require

C = Path("tools/v13/measure.c")
LOADS = 262144


def collect(root):
    rng = random.Random(secrets.randbits(192))
    runner = root / "ramread"
    subprocess.run(
        ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", C, "-o", runner],
        check=True,
    )
    data = []
    for k in range(40):
        size = rng.choice([16, 32, 64])
        combos = [(size, 1)] + rng.sample(
            [
                (size >> a, b)
                for a in range(5)
                for b in (1, 2, 4, 8, 16)
                if (size >> a, b) != (size, 1)
            ],
            6,
        )
        loss = [rng.randrange(3, 46) for _ in combos[1:]]
        target = rng.choice([6, 12, 18, 26, 36])
        schedule = [
            (j, i, rng.randrange(1, 2**32))
            for j in range(8)
            for i in rng.sample(range(7), 7)
        ]
        text = "".join(f"{combos[i][0]} {combos[i][1]} {s}\n" for _, i, s in schedule)
        t = time.time_ns()
        run = subprocess.run(
            [runner], input=text, text=True, capture_output=True, timeout=40, check=True
        )
        marks = list(map(int, run.stdout.split()))
        v = {
            "config": combos,
            "fees": loss,
            "target": target,
            "begin": t,
            "end": time.time_ns(),
            "runs": [
                [j, i, s, z] for (j, i, s), z in zip(schedule, marks, strict=True)
            ],
        }
        data.append(v)
        print(
            k,
            "control",
            round(median(w[3] for w in v["runs"] if w[1] == 0) / LOADS, 2),
            flush=True,
        )
    for name, rows in [("live", data[:32]), ("future", data[32:])]:
        h = lock_files(
            {"raw.json": encode(rows)}, root / (name + ".bin"), root / (name + ".key")
        )
        exclusive(root / (name + ".sha"), h.encode())
    exclusive(
        root / "capture.json",
        encode(
            {
                "compiler": subprocess.check_output(
                    ["cc", "--version"], text=True
                ).splitlines()[0],
                "binary": digest(runner),
                "c": digest(C),
                "driver": digest(Path(__file__)),
            }
        ),
    )


def decode(row):
    cfg = row["config"]
    require(
        len(set(map(tuple, cfg))) == 7
        and len(row["fees"]) == 6
        and row["end"] > row["begin"]
    )
    m = row["runs"]
    require(
        len(m) == 56
        and all(
            m[7 * j][0] == j
            and sorted((a, b) for a, b, _, _ in m[7 * j : 7 * j + 7])
            == [(j, i) for i in range(7)]
            for j in range(8)
        )
    )
    require(all(type(t) is int and t > 0 for j, i, s, t in m))
    a = [[round(t / LOADS, 3) for j, i, s, t in m if i == n] for n in range(7)]
    return {
        "initial": {
            "base": cfg[0],
            "before": a[0][:3],
            "target": row["target"],
            "options": [[u, v, w] for (u, v), w in zip(cfg[1:], row["fees"])],
        },
        "test": [v[:3] for v in a[1:]],
        "verify": [v[3:] for v in a[1:]],
        "control": a[0][3:],
    }


if __name__ == "__main__":
    os.umask(0o077)
    collect(private(sys.argv[1]))

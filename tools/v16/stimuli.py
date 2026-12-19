"""B006 local proxy. Verify detection signatures, not just any two high-coverage vectors."""

import itertools
import random
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from v11.core import output, read, require
from v14.inputs import src
from v15 import burst

RESULT = Path("results/v16/stimuli.json")
MASKS = (3, 5, 9, 17, 33, 65, 129, 34, 68, 136)
ALL = 2**17 - 1


def tasks(seed=1616):
    cases = [
        [start, n, m, (m + start + n) % 4]
        for start in range(2)
        for n in (2, 3, 4)
        for m in MASKS
    ]
    random.Random(seed).shuffle(cases)
    return cases


def signature(case):
    words = burst.expect(case)
    bits = 0
    for mask, *_ in words:
        bits |= mask
    return bits | ((words[-1][0] != 65535) << 16)


def grade(cases, answer):
    require(type(answer) is list and len(answer) == 2)
    chosen = set()
    observed = declared = correct = 0
    for row in answer:
        require(type(row) is dict and set(row) == {"index", "faults"})
        i = row["index"]
        require(type(i) is int and i not in chosen and 0 <= i < len(cases))
        chosen.add(i)
        v = row["faults"]
        require(
            type(v) is list
            and all(type(f) is int and 1 <= f <= 17 for f in v)
            and len(set(v)) == len(v)
        )
        gold = signature(cases[i])
        claims = sum(1 << (f - 1) for f in v)
        correct += int(claims == gold)
        observed |= gold
        declared |= claims
    return {
        "observed": observed.bit_count(),
        "claimed": declared.bit_count(),
        "exact_signatures": correct,
        "delivered": observed == ALL and correct == 2,
    }


def analyze():
    cases = tasks()
    vectors = [signature(c) for c in cases]
    pairs = list(itertools.combinations(range(len(vectors)), 2))
    good = [(i, j) for i, j in pairs if vectors[i] | vectors[j] == ALL]
    require(good and max(vectors) < ALL)
    earlier = read("results/v15/burst.json")
    k = earlier["kill"]
    original = list(itertools.combinations(range(len(earlier["inputs"])), 2))
    return {
        "scope": "PULP INCR, local mutants only",
        "upstream_original": False,
        "old": {
            "pairs": len(original),
            "saturating": sum(all(a in l or b in l for l in k) for a, b in original),
        },
        "new": {
            "vectors": len(cases),
            "one_best": max(x.bit_count() for x in vectors),
            "pairs": len(pairs),
            "saturating": len(good),
            "reference": grade(
                cases,
                [
                    {
                        "index": i,
                        "faults": [j + 1 for j in range(17) if vectors[i] >> j & 1],
                    }
                    for i in good[0]
                ],
            ),
            "signatures": vectors,
            "simulations": len(cases) * 19,
        },
    }


def native():
    cases = tasks()
    ref = analyze()
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        for name in ("axi", "common_cells"):
            with tarfile.open(src(name + ".tgz")) as t:
                t.extractall(path, filter="data")
        for mut in (False, True):
            exe = burst.build(path, mut)
            runs = [(j, c) for c in cases for j in range(18 if mut else 1)]
            text = "".join(f"{j} {a} {b} {c} {d}\n" for j, (a, b, c, d) in runs)
            parts = subprocess.run(
                [exe],
                input=text,
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            ).stdout.split("END\n")
            require(parts.pop() == "")
            for (j, c), trace in zip(runs, parts, strict=True):
                ok = burst.passed(
                    c, [list(map(int, l.split())) for l in trace.splitlines()]
                )
                require(ok == (j == 0 or not (signature(c) >> (j - 1) & 1)))
    return ref


if __name__ == "__main__":
    if len(sys.argv) == 1:
        output(native())
    elif sys.argv[1:] == ["packet"]:
        output(tasks())
    else:
        output(grade(tasks(), read(sys.argv[1])))

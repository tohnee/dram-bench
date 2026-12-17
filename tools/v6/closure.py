"""Search by measured slack. Exploratory calibration, no agent score."""

from itertools import product
from .ddr import R
from v3 import timing
import json


def run():
    trace = []
    chosen = []
    for i, (loads, (minimum, maximum)) in enumerate(zip(timing.PATHS, timing.TARGETS)):
        candidates = sorted(product(timing.DRIVES, repeat=3), key=lambda x: (sum(x), x))
        remaining = list(candidates)
        current = remaining[0]
        while remaining:
            remaining.remove(current)
            lo, hi = timing.bounds(current, loads)
            slacks = [lo - minimum, maximum - hi]
            trace.append(dict(path=i, drives=list(current), slacks=slacks))
            if min(slacks) >= 0:
                chosen.append(list(current))
                break
            if not remaining:
                raise ValueError("no solution")
            # Focus load-dependent delay by changing the last buffer first.
            direction = 1 if slacks[1] < 0 else -1
            current = min(
                remaining,
                key=lambda c: (
                    sum(c),
                    direction * (c[-1] <= current[-1]),
                    sum(abs(x - y) for x, y in zip(c, current)),
                ),
            )
    check = timing.grade(chosen)
    if not check["passed"]:
        raise ValueError("failed combined budget")
    return dict(trace=trace, final=chosen, verification=check, agent_score=None)


if __name__ == "__main__":
    (R / "closure.json").write_text(json.dumps(run(), indent=2) + "\n")

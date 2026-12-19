"""WR to auto-precharge to reopening. Separate final deadlines from observable intermediate timing."""

import sys
from collections import Counter
from functools import partial

from v11.core import output, require
from v12.timing import ALL, RAM, A, probe, profiles
from v13.timing import sources

KEYS = ("nCWL", "nBL", "nRTP", "nWR", "nWTRL", "nRP")


def values(f, speed):
    if f == "DDR5":
        # SK hynix 16Gb pp.396,398,426-428. PRAC disabled only.
        ps, cl, rp = {"DDR5_4800B": (416, 40, 39), "DDR5_5600B": (357, 46, 45)}[speed]

        def ck(t):
            return 997 * t // (1000 * ps) + 1

        return (cl - 2, 8, max(12, ck(7500)), ck(30000), max(16, ck(10000)), rp)
    return {"HBM3": (10, 2, 9, 33, 10, 26), "HBM4": (10, 2, 12, 42, 13, 33)}[f]


def schedule(f, params):
    cwl, bl, rtp, wr, wtr, rp = params
    stack = f != "DDR5"
    freq = 2 if stack else 1
    rd = 256 + freq * (cwl + bl + max(wr - rtp, wtr))
    end = rd + freq * (rtp + rp)
    return {
        "RDA": rd,
        "ACT": end - int(stack),
        "REFab": end + 1,
        "RFMab": end + 1,
        ("REFpb" if stack else "REFsb"): end + 1,
        ("RFMpb" if stack else "RFMsb"): end + 1,
    }


def replay():
    refs = sources()
    sys.path[:0] = [str(RAM / "python"), str(RAM)]
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    data = []
    counts = Counter()
    cases = [("base", 0)] + [
        (key, d) for key in ["nRTP", "nWR", "nRP", "nWTRL"] for d in (-1, 1)
    ]
    for f, o, s, kw in profiles():
        if kw.get("prac") == "on":
            continue
        make = partial(getattr(ramulator.dram, f), org_preset=o, timing_preset=s, **kw)
        params = values(f, s)
        base = schedule(f, params)
        for key, delta in cases:
            alt = {} if not delta else {key: params[KEYS.index(key)] + delta}
            resolved = make(**alt).resolve()[1]
            x = tuple(resolved[k] for k in KEYS)
            require(
                x == tuple(alt.get(k, v) for k, v in zip(KEYS, params, strict=True))
            )
            edges = schedule(f, x)
            checks = {}
            for cmd, edge in edges.items():
                history = [("ACT", A, 0), ("WR", A, 256)]
                if cmd != "RDA":
                    history.append(("RDA", A, edges["RDA"]))
                pos = (
                    ALL
                    if cmd.endswith("ab")
                    else (-1, 0, 0, 0)
                    if cmd.endswith("sb")
                    else A
                )
                observed = probe(
                    DeviceUnderTest(make(**alt)),
                    f,
                    history,
                    cmd,
                    pos,
                    [edge - 1, edge, edge + 1],
                )
                require(observed == "011")
                checks[cmd] = [edge, observed]
            if delta:
                moved = [a for a in edges if edges[a] != base[a]]
                counts[
                    "changed_last"
                    if "ACT" in moved
                    else "only_intermediate"
                    if moved
                    else "masked"
                ] += 1
            data.append(
                {"org": o, "preset": s, "change": [key, delta], "checks": checks}
            )
    return {
        "sources": refs,
        "counts": dict(counts),
        "checks": sum(3 * len(r["checks"]) for r in data),
        "rows": data,
        "coverage_jedec": None,
        "base_profiles": len(data) // len(cases),
        "scope": "DDR5 tCCD_WTRA from vendor, remaining scope and HBM timing are implementation checks",
    }


if __name__ == "__main__":
    output(replay())

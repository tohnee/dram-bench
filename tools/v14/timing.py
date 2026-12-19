"""Compare a dynamic DDR5 command gate and compound HBM constraints at issue edges."""

import subprocess
import sys
import tempfile
from collections import Counter
from functools import partial
from pathlib import Path

from v11.core import output, require
from v12.timing import RAM, A, B, G, probe, profiles
from v13.timing import sources


def hardware(packet):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "gate"
        subprocess.run(
            [
                "iverilog",
                "-g2012",
                "-s",
                "tb",
                "-o",
                exe,
                Path(__file__).with_name("guard.sv"),
            ],
            check=True,
        )
        return subprocess.run(
            ["vvp", exe],
            input=packet,
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        ).stdout.splitlines()


def bits(fn, edge):
    return "".join(str(int(fn(t))) for t in [edge - 1, edge, edge + 1])


def ddr5(dev, speed):
    short = 24 if speed == "DDR5_4800B" else 28
    act = [("ACT", A, 0), ("ACT", B, 64), ("ACT", G, 128)]
    for offset in [8, short - 8, short, short * 2 - 8]:
        for target in [A, B]:
            for mask in [0, 1, 2]:
                delay = short if mask == 0 else short * 2
                edge = max(256 + delay, 256 + offset + 8)
                history = act + [("WR", A, 256), ("WR", G, 256 + offset)]
                native = probe(
                    dev(), "DDR5", history, "WR", target, [edge - 1, edge, edge + 1]
                )
                require(native is not None)
                packet = (
                    "1 0 0 0 1 0 0\n"
                    + f"0 1 0 0 1 256 {short}\n0 1 1 1 1 {256 + offset} {short}\n"
                )
                for t in [edge - 1, edge, edge + 1]:
                    packet += f"0 0 0 {int(mask == 1)} {int(mask != 2)} {t} {short}\n"
                yield (
                    packet,
                    {
                        "offset": offset,
                        "scope": "bank" if target == A else "sibling",
                        "mode": ["JW", "RMW", "unknown"][mask],
                        "edge": edge,
                        "native": native,
                        "fixed_short": bits(
                            lambda t, offset=offset: (
                                t >= max(256 + short, 264 + offset)
                            ),
                            edge,
                        ),
                        "fixed_long": bits(
                            lambda t, offset=offset: (
                                t >= max(256 + short * 2, 264 + offset)
                            ),
                            edge,
                        ),
                    },
                )


def hbm(dev, f):
    # ticks = 2 per CK. Column-to-PREpb and PREpb-to-ACT use +1 and -2 ticks respectively.
    wr, rtp, rp, wtr = (33, 9, 26, 10) if f == "HBM3" else (42, 12, 33, 13)
    for gap in [12 + wtr, 12 + wr - rtp - 1, 12 + wr - rtp, 12 + wr - rtp + 1, 12 + wr]:
        hist = [("ACT", A, 0), ("WR", A, 256), ("RD", A, 256 + 2 * gap)]
        write = 256 + 2 * (12 + wr) + 1
        read = 256 + 2 * (gap + rtp) + 1
        edge = max(write, read)

        def run(op, t, history, **params):
            val = probe(dev(**params), f, history, op, A, [t - 1, t, t + 1])
            require(val is not None)
            return val

        base = run("PREpb", edge, hist)
        again = run("ACT", edge + 2 * rp - 2, hist + [("PREpb", A, edge)])
        changes = {
            name: run("PREpb", edge, hist, **{name: n - 1})
            for name, n in [("nWR", wr), ("nRTP", rtp)]
        }
        yield {
            "gap_ck": gap,
            "limiter": "equal" if read == write else "wr" if write > read else "rd",
            "pre": base,
            "reopen": again,
            "minus_one_ck": changes,
        }


def replay():
    refs = sources()
    sys.path[:0] = [str(RAM / "python"), str(RAM)]
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    rows = []
    wires = ""
    stacks = []
    for family, org, speed, kwargs in profiles():
        if kwargs.get("prac") == "on":
            continue
        make = partial(
            getattr(ramulator.dram, family),
            org_preset=org,
            timing_preset=speed,
            **kwargs,
        )

        def dev(make=make, **params):
            o = make(**params)
            require(all(o.resolve()[1][n] == v for n, v in params.items()))
            return DeviceUnderTest(o)

        if family == "DDR5":
            for data, row in ddr5(dev, speed):
                rows.append(row | {"org": org, "speed": speed})
                wires += data
        else:
            stacks.extend(r | {"org": org} for r in hbm(dev, family))
    responses = hardware(wires)
    require(len(responses) == 5 * len(rows))
    for i, r in enumerate(rows):
        seq = "".join(responses[5 * i : 5 * i + 5])
        require(seq == "11011")
        r["rtl"] = seq[2:]

    def counts(group):
        return {
            key: {
                "early": sum(r[key][0] == "1" for r in group),
                "late": sum(r[key][1] == "0" for r in group),
                "exact": sum(r[key] == "011" for r in group),
            }
            for key in ["fixed_short", "fixed_long", "rtl", "native"]
        }

    return {
        "ddr": rows,
        "hbm": stacks,
        "references": refs,
        "certification": False,
        "ddr_minima": counts([r for r in rows if r["mode"] != "unknown"]),
        "ddr_conservative": counts([r for r in rows if r["mode"] == "unknown"]),
        "hbm_counts": {
            k: dict(Counter(r[k] for r in stacks)) for k in ("pre", "reopen")
        },
        "detected": sum(
            v != r["pre"] for r in stacks for v in r["minus_one_ck"].values()
        ),
    }


if __name__ == "__main__":
    output(replay())

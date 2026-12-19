"""Counterfactual issue probes with separate, versioned local and pinned simulator witnesses."""

import sys

from v7 import protocol
from v11.core import encode, require, sha
from v12 import timing as device
from v15 import timing


def bank_contrasts():
    """Swap just the target address, keeping each prefix, command and probe time fixed."""
    act = [[0, "ACT", 0, 0]]
    two = act + [[20, "ACT", 0, 1], [40, "ACT", 1, 0]]
    rows = []
    for rate, width in protocol.PROFILES:
        for case, prefix, op, start, ok, bad in [
            ("open", act, "RD", 55, (0, 0), (0, 1)),
            ("spacing", act, "ACT", 8, (1, 0), (0, 1)),
            ("read", two + [[135, "RD", 0, 0]], "RD", 143, (1, 0), (0, 1)),
            ("turnaround", two + [[135, "WR", 0, 0]], "RD", 195, (1, 0), (0, 1)),
            ("write", two + [[135, "WR", 0, 0]], "WR", 143, (1, 0), (0, 1)),
            ("precharge", act + [[130, "PREpb", 0, 0]], "ACT", 145, (1, 0), (0, 0)),
        ]:
            # Different bank/group relabellings in each profile.
            gx, bx = protocol.PROFILES.index((rate, width)), (rate // 100 + width) % 4
            bx ^= gx
            for dest, expected in [(ok, True), (bad, False)]:
                rows.append(
                    {
                        "id": str(len(rows)),
                        "rule": case,
                        "speed": rate,
                        "width": width,
                        "prefix": [[t, c, g ^ gx, b ^ bx] for t, c, g, b in prefix],
                        "query": [op, dest[0] ^ gx, dest[1] ^ bx],
                        "ticks": [start + 1, start, start + 2],
                        "expected": [expected] * 3,
                    }
                )
    return rows


def timing_gate(rate, width, prefix, query):
    """Extend v7 only for the two additional spacing relations in the local DRAM model."""
    # Reject a prefix already invalid under either of the added gates.
    for i, event in enumerate(prefix):
        if extra_gates(rate, width, prefix[:i], event):
            raise ValueError("illegal precharge history")
    gates = protocol.violations(rate, width, prefix, query)
    return sorted(set(gates + extra_gates(rate, width, prefix, query)))


def extra_gates(rate, width, prefix, query):
    gates = []
    t, op, _, _ = query
    for at, prev, _, _ in prefix:
        if prev == "PREpb" and op in ("PREpb", "PREab") and t - at < 2:
            gates.append("nPPD")
        if (
            prev == "REFab"
            and op == "PREab"
            and t - at < protocol.limits(rate, width)["tRFC1_REFab"]
        ):
            gates.append("nRFC")
    return sorted(set(gates))


def gaps():
    rows = []
    for speed, width in protocol.PROFILES:
        pre = [[0, "ACT", 0, 0], [40, "ACT", 1, 0], [180, "PREpb", 0, 0]]
        for prefix, op, bank, spacing in [
            (pre, "PREpb", [1, 0], 2),
            (pre, "PREab", [0, 0], 2),
            (
                [[0, "REFab", 0, 0]],
                "PREab",
                [0, 0],
                protocol.limits(speed, width)["tRFC1_REFab"],
            ),
        ]:
            ticks = [prefix[-1][0] + spacing + x for x in [-1, 0, 1]]
            q = [op, *bank]
            rows.append(
                {
                    "speed": speed,
                    "width": width,
                    "prefix": prefix,
                    "query": q,
                    "ticks": ticks,
                    "old": [
                        not protocol.violations(speed, width, prefix, [t, *q])
                        for t in ticks
                    ],
                    "strict": [
                        not timing_gate(speed, width, prefix, [t, *q]) for t in ticks
                    ],
                }
            )
    return rows


def chain():
    """Change a single timing value under the same unordered, asymmetric probes."""
    out = []
    for f, o, s, kw in device.profiles():
        if kw.get("prac") == "on":
            continue
        base = timing.values(f, s)
        for j, cmd in enumerate(timing.schedule(f, base)):
            key = "nWR" if cmd == "RDA" else "nRP"
            idx = timing.KEYS.index(key)
            edge = timing.schedule(f, base)[cmd]
            for shift in [-1, 1]:
                x = list(base)
                x[idx] += shift
                bounds = timing.schedule(f, x)
                hist = [["ACT", 0], ["WR", 256]]
                if cmd != "RDA":
                    hist.append(["RDA", bounds["RDA"]])
                offsets = [
                    [0, 4, -3],
                    [0, -2, -1],
                    [2, 3, 0],
                    [-4, -1, 0],
                    [4, 0, 3],
                    [0, -3, 2],
                ][j]
                ticks = [edge + d for d in offsets]
                expected = [t >= bounds[cmd] for t in ticks]
                out.append(
                    (
                        {
                            "family": f,
                            "org": o,
                            "preset": s,
                            "options": kw,
                            "override": {key: x[idx]},
                            "prefix": hist,
                            "query": cmd,
                            "ticks": ticks,
                        },
                        expected,
                    )
                )
    return out


def check_native():
    pins = timing.sources()
    sys.path[:0] = [str(device.RAM / "python"), str(device.RAM)]
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    matches = list(protocol.native(bank_contrasts()))
    results = []
    for r in gaps():
        cfg = ramulator.dram.DDR5(
            org_preset=f"DDR5_16Gb_x{r['width']}",
            timing_preset=f"DDR5_{r['speed']}B",
            rank=1,
        )
        pos = device.ALL if r["query"][0] == "PREab" else device.G
        history = [
            (c, device.ALL if c == "REFab" else (g, b, 0, 0), t)
            for t, c, g, b in r["prefix"]
        ]
        obs = device.probe(
            DeviceUnderTest(cfg), "DDR5", history, r["query"][0], pos, r["ticks"]
        )
        require(obs == "011" and r["strict"] == [False, True, True])
        results.append(obs)
    labels = []
    for row, y in chain():
        f = row["family"]
        cfg = getattr(ramulator.dram, f)(
            org_preset=row["org"],
            timing_preset=row["preset"],
            **row["options"],
            **row["override"],
        )
        cmd = row["query"]
        addr = (
            device.ALL
            if cmd.endswith("ab")
            else (-1, 0, 0, 0)
            if cmd.endswith("sb")
            else device.A
        )
        hist = [(c, device.A, t) for c, t in row["prefix"]]
        obs = device.probe(DeviceUnderTest(cfg), f, hist, cmd, addr, row["ticks"])
        device.require(obs == "".join(str(int(v)) for v in y), str((row, obs, y)))
        labels.append(y)
    return {
        "refs": pins,
        "X16": sha(encode([r["device"] for r in matches])),
        "additional": results,
        "X59": sha(encode(labels)),
    }

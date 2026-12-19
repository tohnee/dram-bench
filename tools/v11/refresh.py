"""Independently compute scoped readiness from a small public-model table. No JEDEC certification."""

import sys
from pathlib import Path
from v11.core import output, require, digest

RAM = Path("vault/v7/ram")
# DDR5 density per die; HBM2 density per pseudochannel. Columns are ab, sb/pb, other-bank ns.
TABLE = {
    "DDR5": {8: (195, 115, 30), 16: (295, 130, 30), 32: (410, 190, 30)},
    "HBM2": {1: (160, 160, 8), 2: (260, 160, 8), 4: (350, 200, 8), 8: (450, 200, 8)},
}
RATES = {"DDR5": [4800, 5600, 6400], "HBM2": [1600, 2000, 2400]}


def cycles(family, rate, ns):
    ps = 2000000 // rate
    if family == "DDR5":
        return ns * 997 // ps + 1
    return (ns * 1000 + ps - 1) // ps


def matrix(family, density, rate):
    allbank, local, other = [cycles(family, rate, t) for t in TABLE[family][density]]
    # ((command, group, bank, time), ...) and queried ACT group, bank, pseudochannel.
    ab = (("REFab", -1, -1, 0),)
    ddr = family == "DDR5"
    single = (("REFsb" if ddr else "REFpb", -1 if ddr else 0, 0, 0),)
    yield "all", ab, (1, 1, 0), allbank
    yield "same", single, (0, 0, 0), local
    yield "same_index_other_group", single, (1, 0, 0), local if ddr else other
    yield "other_index", single, (0, 1, 0), other
    if ddr:
        yield "management_all", (("RFMab", -1, -1, 0),), (0, 0, 0), allbank
        yield "management_same", (("RFMsb", -1, 0, 0),), (1, 0, 0), local
        yield "management_other", (("RFMsb", -1, 0, 0),), (1, 1, 0), other
    else:
        history = single + (("REFpb", 1, 1, other),)
        yield "two_refresh_first_bank", history, (0, 0, 0), max(local, 2 * other)
        yield "two_refresh_second_bank", history, (1, 1, 0), other + local
        yield "two_refresh_third_bank", history, (0, 1, 0), 2 * other
        yield "other_pc", ab, (0, 0, 1), None


def replay():
    sys.path[:0] = [str(RAM / "python"), str(RAM)]
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    out = []
    for family, table in TABLE.items():
        for density in table:
            for rate in RATES[family]:
                ddr = family == "DDR5"
                org = f"{family}_{density}Gb" + ("_x8" if ddr else "")
                speed = f"{family}_{rate}" + ("B" if ddr else "Mbps")
                for label, hist, (g, b, pc), edge in matrix(family, density, rate):

                    def probe(override, points):
                        model = getattr(ramulator.dram, family)(
                            org_preset=org, timing_preset=speed, **override
                        )
                        dev = DeviceUnderTest(model)
                        for name, group, bank, t in hist:
                            addr = dev.addr_vec(
                                BankGroup=group,
                                Bank=bank,
                                Row=-1,
                                Column=-1,
                                **({"Sid": -1} if not ddr and bank < 0 else {}),
                            )
                            if not dev.probe(name, addr, t).ready:
                                return None
                            dev.issue(name, addr, t)
                        tgt = dev.addr_vec(
                            BankGroup=g,
                            Bank=b,
                            **({} if ddr else {"PseudoChannel": pc}),
                        )
                        return [dev.probe("ACT", tgt, tick).ready for tick in points]

                    # The model timestamps at CA issue, ACT takes two cycles.
                    unshifted = probe({}, [edge - 1, edge, edge + 1]) if edge else None
                    if edge:
                        edge -= 1
                    points = [edge - 1, edge, edge + 1] if edge else [1, 2, 3]
                    expected = [tick >= edge for tick in points] if edge else [True] * 3
                    actual = probe({}, points)
                    require(actual is not None)
                    faults = {}
                    if edge:
                        base = getattr(ramulator.dram, family)(
                            org_preset=org, timing_preset=speed
                        ).resolve()[1]
                        fields = {
                            "REFab": ["nRFC"],
                            "RFMab": ["nRFM"],
                            "REFsb": ["nRFCsb", "nREFSBRD"],
                            "RFMsb": ["nRFMsb", "nREFSBRD"],
                            "REFpb": ["nRFCpb", "nRREFD"],
                        }
                        for key in fields[hist[0][0]]:
                            for sign in (-1, 1):
                                changed = probe({key: base[key] + sign}, points)
                                faults[key + format(sign, "+d")] = (
                                    "prefix_blocked"
                                    if changed is None
                                    else (
                                        "detected" if changed != actual else "unchanged"
                                    )
                                )
                    out.append(
                        dict(
                            org=org,
                            speed=speed,
                            history=[list(r) for r in hist],
                            case=label,
                            act=[g, b, pc],
                            ticks=points,
                            expected=expected,
                            native=actual,
                            unshifted=unshifted,
                            faults=faults,
                        )
                    )
    return {
        "model_hashes": {
            n: digest(RAM / f"python/ramulator/dram/{n}.py") for n in ["ddr5", "hbm2"]
        },
        "rows": out,
        "summary": summarize(out),
    }


def summarize(rows):
    expected = [y for r in rows for y in r["expected"]]
    native = [y for r in rows for y in r["native"]]
    from collections import Counter

    mutations = Counter(v for r in rows for v in r["faults"].values())
    unique = set((r["org"], r["speed"], k) for r in rows for k in r["faults"])
    detected = set(
        (r["org"], r["speed"], k)
        for r in rows
        for k, v in r["faults"].items()
        if v == "detected"
    )
    return dict(
        mutation_observations=dict(mutations),
        unique_faults=len(unique),
        distinct_detected=len(detected),
        naive_disagreements=sum(
            r["unshifted"] is not None and r["unshifted"] != r["expected"] for r in rows
        ),
        histories=len(rows),
        probes=len(expected),
        mismatches=sum(a != b for a, b in zip(expected, native, strict=True)),
        always_ready=sum(expected) / len(expected),
        complete_histories=sum(r["native"] == r["expected"] for r in rows),
        edge_histories=sum(r["case"] != "other_pc" for r in rows),
        scope_controls=sum(r["case"] == "other_pc" for r in rows),
    )


if __name__ == "__main__":
    output(replay())

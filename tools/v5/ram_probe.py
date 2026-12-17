"""Run only with the pinned Ramulator shared libraries. No model input."""

import csv
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import ramulator
from tests.device_timings.harness import DeviceUnderTest

FAMILIES = "DDR3 DDR4 DDR5 GDDR6 GDDR7 LPDDR5 LPDDR6 HBM1 HBM2 HBM3 HBM4".split()


def problem(err):
    import ast

    msg = str(err)
    if isinstance(err, ValueError) and ": unresolved timings [" in msg:
        return sorted(ast.literal_eval(msg[msg.index("[") : msg.index("]") + 1]))
    raise err


def probe(family, cls, org, speed):
    def new():
        return DeviceUnderTest(cls(org_preset=org, timing_preset=speed))

    dut = new()
    refresh = new()
    a = dut.addr_vec()
    t = 0
    act = "ACT"
    if family.startswith("LPDDR"):
        act = "ACT1"
        dut.issue(act, a, 0)
        t = dut.get_first_ready_clk("ACT2", a, 1)
        dut.issue("ACT2", a, t)
    else:
        dut.issue(act, a, 0)
    all_banks = dut.addr_vec(
        **{
            key: dut.ALL
            for key in ("BankGroup", "Bank", "Row", "Column")
            if key in dut.level_names
        }
    )
    refresh.issue("REFab", all_banks, 0)
    anchor = "ACT2" if t else "ACT"
    if t:
        refresh.issue("ACT1", a, refresh.timings["nRFC"] - 1 - t)
    suffix = "_S" if family == "LPDDR6" else ""
    limits = dut.timings
    gates = [
        (dut, t, "RD" + suffix, ["nRCD", "nRCDRD", "nRCDr"]),
        (dut, t, "WR" + suffix, ["nRCD", "nRCDWR", "nRCDw"]),
        (dut, t, "PREpb", ["nRAS"]),
        (dut, t, "PREab", ["nRAS"]),
        (refresh, 0, anchor, ["nRFC", "nRFCab"]),
    ]
    row = [family, org, speed, t, dut.tick_multiplier]
    for device, start, command, options in gates:
        (threshold,) = [limits[k] for k in options if k in limits]
        # Timing limits refer to the final command beat. Compare first beats.
        before = anchor if start or device is dut else "REFab"
        delta_ck = cls.command_cycles.get(before, 1) - cls.command_cycles.get(
            command, 1
        )
        threshold += int(delta_ck * dut.tick_multiplier)
        if threshold <= 1:
            raise ValueError("nonpositive or unprobeable timing limit")
        points = [device.probe(command, a, start + threshold + dt) for dt in (-1, 0, 1)]
        row.extend(
            [
                threshold,
                "".join(str(int(p.timing_OK)) for p in points),
                "".join(str(int(p.ready)) for p in points),
            ]
        )
    return row


def matched_ddr4():
    """Local probes selected for matched timing parameters, not full-device equivalence."""
    rows = {}
    gates = {"nRCD": 13, "nRAS": 32, "nRRDS": 4, "nCCDS": 4, "nRFC": 243}
    for tag, events, op, ticks in [
        ("activate-read", [(0, "ACT")], "RD", [1, 12, 13, 14]),
        ("activate-write", [(0, "ACT")], "WR", [1, 12, 13, 14]),
        ("activate-precharge", [(0, "ACT")], "PRE", [1, 31, 32, 33]),
        ("all-precharge", [(0, "ACT")], "PREA", [1, 31, 32, 33]),
        ("refresh-recovery", [(0, "REF")], "ACT", [1, 242, 243, 244]),
        ("other-group-activate", [(0, "ACT")], "ACT/g1", [1, 3, 4, 5]),
        (
            "other-group-read",
            [(0, "ACT"), (8, "ACT/g1"), (32, "RD")],
            "RD/g1",
            [33, 35, 36, 37],
        ),
    ]:
        dut = DeviceUnderTest(
            ramulator.dram.DDR4(
                org_preset="DDR4_4Gb_x8", timing_preset="DDR4_1866M", rank=1
            )
        )
        if any(dut.timings[k] != v for k, v in gates.items()):
            raise ValueError("profile drift")

        def command(name):
            base = name.split("/")[0]
            if name in ("REF", "PREA"):
                return (
                    "REFab" if name == "REF" else "PREab",
                    dut.addr_vec(BankGroup=-1, Bank=-1, Row=-1, Column=-1),
                )
            return (
                {"PRE": "PREpb"}.get(base, base),
                dut.addr_vec(BankGroup=int(name.endswith("/g1"))),
            )

        for t, name in events:
            dut.issue(*command(name), t)
        rows["ddr4/" + tag] = dict(
            prefix=events,
            query=op,
            ticks=ticks,
            observed=[dut.probe(*command(op), t).ready for t in ticks],
        )
    return dict(org="DDR4_4Gb_x8", speed="DDR4_1866M", limits=gates, rows=rows)


def run(folder, tests):
    by_module = Counter()
    suite = ET.parse(tests).find("testsuite")
    for test in suite.findall("testcase"):
        if len(test):
            raise ValueError(test.attrib["name"])
        by_module[test.attrib["classname"].split(".")[-1]] += 1
    if sum(by_module.values()) != 185:
        raise ValueError("unexpected upstream test count")
    rows, errors = [], []
    for family in FAMILIES:
        cls = getattr(ramulator.dram, family)
        for org in sorted(cls.org_presets):
            for speed in sorted(cls.timing_presets):
                try:
                    rows.append(probe(family, cls, org, speed))
                except Exception as err:
                    errors.append(
                        [family, org, speed, type(err).__name__, problem(err)]
                    )
    header = ["family", "organization", "speed", "act_anchor_tick", "ticks_per_ck"]
    counts = {}
    for i, op in enumerate(["read", "write", "pre_bank", "pre_all", "refresh_to_act"]):
        header.extend([op + "_" + h for h in ("limit_ticks", "timing", "ready")])
        counts[op] = dict(Counter(r[6 + 3 * i] + "/" + r[7 + 3 * i] for r in rows))
    with (folder / "ramulator.csv").open("w", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows([header] + rows)
    result = dict(
        upstream="7bead6cb7c4b03e095c6d4769ae3181a8e0bf6da",
        upstream_tests_passed=by_module,
        model_score=None,
        jedec_clause_coverage=None,
        families=dict(Counter(r[0] for r in rows)),
        configurations=len(rows),
        probe_points=len(rows) * 15,
        observed_timing_and_ready=counts,
        exceptions=errors,
        matched_ddr4=matched_ddr4(),
    )
    (folder / "ramulator.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({**result, "exceptions": len(errors)}))


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])

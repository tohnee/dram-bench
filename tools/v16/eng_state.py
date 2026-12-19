"""Equal-length paired constraints. Labels are obtained from normalized OpenSTA state, not filenames."""

import random
import tempfile
from pathlib import Path

from v11.core import encode, read, require, sha
from v15 import state

BLOCKS = [
    ("pmu", "cmd_valid_i", "throttle_o"),
    ("trefi_ctrl", "temp_celsius_i*", "trefi_cycles_o*"),
]


def cases():
    rng = random.Random(7085)
    for block, pin, out in BLOCKS:
        for period in (2, 4):
            ref = next(state.rules(pin, out, period))[1]
            for i, (target, different) in enumerate(
                [
                    (str(period) + ".000", str(period) + ".075"),
                    ("0.130", "0.135"),
                    ("0.050", "0.045"),
                    ("0.200", "0.175"),
                    ("0.700", "0.705"),
                    ("0.100", "0.095"),
                    ("0.800", "0.795"),
                    ("rst_ni", pin),
                ]
            ):
                canonical = [ref[0].replace(str(period), str(period) + ".000")]
                for j, value in enumerate(
                    ["0.13", "0.05", "0.2", "0.7", "0.1", "0.8"], 1
                ):
                    canonical.append(ref[j].replace(value, f"{float(value):.3f}"))
                canonical.append(ref[-1])
                order = list(range(1, len(ref)))
                rng.shuffle(order)
                for is_same in [True, False]:
                    commands = canonical[:]
                    require(commands[i].count(target) == 1)
                    if not is_same:
                        commands[i] = commands[i].replace(target, different)
                    yield (
                        {
                            "block": block,
                            "reference": ref,
                            "candidate": [commands[k] for k in [0, *order]],
                        },
                        [is_same],
                    )


def native():
    lib = state.source("nangate.lib").resolve()
    records = []
    for block, pin, out in BLOCKS:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            build = state.pmu if block == "pmu" else state.netlist
            build(root, lib)
            refs = {}
            for item, expected in cases():
                if item["block"] != block:
                    continue
                key = tuple(item["reference"])
                if key not in refs:
                    refs[key] = state.analyze(
                        root, lib, block, pin, out, item["reference"]
                    )
                a = refs[key]
                b = state.analyze(root, lib, block, pin, out, item["candidate"])
                require(a["stable"] and b["stable"])
                equal = a["state"] == b["state"]
                require([equal] == expected)
                records.append(
                    [equal, a["slack"] == b["slack"], a["state"], b["state"]]
                )
    old = read("results/v15/state.json")["rows"]
    prior = [z for z in old if z["case"] != "reference"]
    return {
        "n": len(records),
        "equivalent": sum(r[0] for r in records),
        "old_key_hits": sum(
            (r["case"] in {"permuted", "numeric"}) == r["state_equal"] for r in prior
        ),
        "sha256": sha(encode(records)),
        "slack_only_missed": sum(not eq and same for eq, same, *_ in records),
    }

"""Public software and platform records. No device-level failures inferred."""

import ast
import re

from v11.core import output, require

from v13.assets import source


def gem5(key):
    parsed = ast.parse(source(key).read_text())
    d = {}
    for c in parsed.body:
        if not isinstance(c, ast.ClassDef) or not c.name.startswith("DDR5_"):
            continue
        attrs = {}
        for x in c.body:
            if (
                isinstance(x, ast.Assign)
                and isinstance(x.targets[0], ast.Name)
                and x.targets[0].id in ["tCWL", "tWTR", "tWTR_L", "tCK", "tBURST"]
            ):
                t = ast.literal_eval(x.value)
                require(t.endswith("ns"))
                attrs[x.targets[0].id] = round(float(t[:-2]) * 1000)
        require(len(attrs) == 5)
        d[c.name] = attrs
    return d


def replay():
    data = gem5("gem")
    require(data == gem5("gem2") and len(data) == 3)
    header = "".join(source("ghh").read_text().split())
    program = "".join(source("gcpp").read_text().split())
    definition = source("gem").read_text()
    require(
        "tWL(_p.tCWL)" in program
        and "wrToRdDlySameBG(tWL+_p.tBURST_MAX+_p.tWTR_L)" in program
    )
    require(
        "returntBURST+tWTR+tWL;" in header
        and "tBURST_MAX = Param.Latency(Self.tBURST" in definition
    )
    cases = {}
    for name, v in data.items():
        require(v["tBURST"] == v["tCK"] * 8)
        entries = {}
        for field in ["tWTR_L", "tWTR"]:
            # Candidate residual from the 2023 grade table, subject to rate applicability.
            term = (
                max(16 * v["tCK"], 10000)
                if field.endswith("_L")
                else max(4 * v["tCK"], 2500)
            )
            observed = v["tCWL"] + v["tBURST"] + v[field]
            require(v[field] - term == v["tCWL"])
            entries[field] = {
                "implemented_ps": observed,
                "remove_duplicate_ps": observed - v["tCWL"],
                "difference_ps": v["tCWL"],
                "same_term_repeated": True,
                "manual_rate_in_scope": name == "DDR5_4400_4x8",
            }
        cases[name] = entries
    log = source("nccl").read_text()
    require("NVIDIA H100 80GB HBM3" in log and "allreduce performance" in log)
    counters = re.findall(r"DRAM (Correctable|Uncorrectable)\s*:\s*(\d+)", log)
    require(counters == [("Correctable", "0"), ("Uncorrectable", "0")] * 2)
    require(
        "Volatile" in log
        and "Aggregate" in log
        and re.search(r"Remapping Failure Occurred\s*:\s*No", log)
    )
    return {
        "gem5_3490": cases,
        "method": "pinned source and arithmetic, no simulator build",
        "nccl_1453": {
            "unit": "H100 80GB HBM3 GPU snapshot",
            "volatile_ce_ue": [0, 0],
            "aggregate_ce_ue": [0, 0],
            "remap_failed": False,
            "can_attribute_to_die": False,
            "exposure_hours": None,
            "root_cause": None,
        },
        "verified_die_trajectories": {k: 0 for k in ("DDR5", "HBM3", "HBM4")},
        "natural_failure_counts": dict.fromkeys(("DDR5", "HBM3", "HBM4")),
    }


if __name__ == "__main__":
    output(replay())

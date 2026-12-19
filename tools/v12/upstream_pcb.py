"""B097. Score numeric gates on the actual DeepPCB DDR boards. No pcbnew required."""

import csv
import math
import re

from v11.core import digest, require

NETS = [f"DQ{i:02}_A" for i in range(8)] + ["DMI_0A", "DQ_S0_P", "DQ_S0_N"]
BOARD = "lpddr4-test-board.kicad_pcb"
TASK = "ddr-length-match"


def arc(start, mid, end):
    # Inscribed angle at mid selects the *other* arc. Includes major arcs.
    (x, y), (u, v), (r, s) = start, mid, end
    a, b, c, d = x - u, y - v, r - u, s - v
    cross = abs(a * d - b * c)
    require(cross > 0)
    diameter = math.hypot(a, b) * math.hypot(c, d) * math.dist(start, end) / cross
    return diameter * math.atan2(cross, -(a * c + b * d))


def point(body, key):
    return tuple(
        map(float, re.search(r"\(" + key + r" ([-.0-9]+) ([-.0-9]+)\)", body).groups())
    )


def measure(text):
    lengths = {k: 0.0 for k in NETS}
    vias = {k: 0 for k in NETS}
    for typ, body in re.findall(
        r"^\t\((segment|via|arc)\b(.*?)^\t\)", text, re.MULTILINE | re.DOTALL
    ):
        n = re.search(r'\(net "([^"]+)"\)', body)
        if not n or n[1] not in lengths:
            continue
        name = n[1]
        if typ == "via":
            vias[name] += 1
            continue
        p, q = point(body, "start"), point(body, "end")
        lengths[name] += (
            math.dist(p, q) if typ == "segment" else arc(p, point(body, "mid"), q)
        )
    spread = max(lengths.values()) - min(lengths.values())
    strobe = abs(lengths["DQ_S0_P"] - lengths["DQ_S0_N"])
    missing = [k for k, x in lengths.items() if x == 0]
    return {
        "mm": {k: round(x, 6) for k, x in lengths.items()},
        "via_counts": vias,
        "spread_mm": round(spread, 6),
        "strobe_mm": round(strobe, 6),
        "missing": missing,
        "gates": {}
        if missing
        else {
            "R1": spread <= 1.27 + 1e-9,
            "R2": strobe <= 0.508 + 1e-9,
            "R5": len(set(vias.values())) == 1,
        },
    }


def replay(root):
    boards = root / "tasks" / TASK
    controls = {
        k: measure((boards / k / BOARD).read_text())
        for k in ("answer-key", "starting-board")
    }
    require(controls["answer-key"]["gates"] == {"R1": True, "R2": True, "R5": True})
    rows = {}
    with (root / "rollouts/results.csv").open() as f:
        for r in csv.DictReader(f):
            if r["task"] != TASK:
                continue
            name = r["rollout"]
            require(
                name not in rows
                and re.fullmatch(r"[\w.-]+", name)
                and name not in [".", ".."]
            )
            path = root / "rollouts" / TASK / name / "project" / BOARD
            require(digest(path) == r["board_sha256"])
            m = measure(path.read_text())
            failed = r["failed_gates"].split()
            rows[name] = dict(
                **m,
                upstream_failed=failed,
                upstream_pass=r["verdict"] == "PASS",
                disagree=[k for k, v in m["gates"].items() if v != (k not in failed)],
            )
    valid = [r for r in rows.values() if r["gates"]]
    require(len(rows) == 48 and valid)
    return {
        "task": TASK,
        "scope": "one LPDDR4 board, 11 named nets; copper lengths excluding via barrels. No continuity, coupling, SI or DRC signoff.",
        "boards": len(rows),
        "upstream_pass": sum(r["upstream_pass"] for r in rows.values()),
        "scored": len(valid),
        "all_three": sum(all(r["gates"].values()) for r in valid),
        "pass_by_gate": {
            k: sum(r["gates"][k] for r in valid) for k in valid[0]["gates"]
        },
        "disagreements": sum(len(r["disagree"]) for r in valid),
        "controls": controls,
        "history": rows,
    }

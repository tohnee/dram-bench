"""Forward qualification only. Historical qualifications are per requested profile."""

import argparse

from v11.core import bounded, output, read, require
from v12.events import MODELS

from v13.panel import BASE, R, admit


def qualify(records, design, reference):
    require(all(type(records[k]["points"]) is list for k in ("repair", "refresh")))
    admission = admit(records)
    require(len(reference) == 36 and all(bounded(v, 0, 100) for v in reference))
    require(type(design) == list and len(design) == len(reference))
    ok = all(
        x["outcome"] == "valid"
        and bounded(x["utility"], -300, u + 1e-6)
        and abs(x["utility"] - u) <= 1e-6
        for x, u in zip(design, reference)
    )
    return {
        "checks": admission["checks"] | {"design": ok},
        "pass_gate": admission["passed"] and ok,
        "weight": 0,
        "comparison_tracks": ["route", "rescue"] if admission["passed"] and ok else [],
        "production": False,
    }


def replay():
    ref = [r["reference"] for r in read(R / "controls.json")["design"]]
    old = read(BASE)["models"]
    raw = read(R / "panel.json")["models"]
    out = {m: qualify(old[m], raw[m]["design"]["scores"], ref) for m in MODELS}
    return {
        "next_round": out,
        "trial_unchanged": True,
        "carry_forward_by_requested_name": True,
        "rankable": False,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--submission",
        help="Custodian-scored JSON containing repair, refresh and design",
    )
    args = cli.parse_args()
    if args.submission:
        x = read(args.submission)
        output(
            qualify(
                x,
                x["design"],
                [r["reference"] for r in read(R / "controls.json")["design"]],
            )
        )
    else:
        output(replay())

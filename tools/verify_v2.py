"""Recheck calibration, probes and the reproducibility of the offline release."""

import json
import subprocess
import sys

import box
import external
import fab
import layout
import repairs
import rtllm
import silicon
from export import root


def main():
    def compare(name, val):
        if val != json.loads((root / "results/v2" / name).read_text()):
            raise ValueError("changed " + name)
        print("verified", name, flush=True)

    print(box.preflight(), external.prepare(external.BASE, "verify"), flush=True)
    subprocess.run(
        [sys.executable, str(root / "tools/freeze.py"), "--check-bases"], check=True
    )
    compare("rtllm-controls.json", rtllm.controls())
    compare("sky130.json", fab.sweep())
    target = json.loads((root / "results/v2/silicon.json").read_text())
    if target["ngspice"] != silicon.verify_spice(silicon.tasks()):
        raise ValueError("RC drift")
    panel = json.loads(repairs.PANEL.read_text())
    results = repairs.controls(panel, external.BASE)
    previous = json.loads((root / "results/v2/qualification.json").read_text())
    if len(results) != 14 or any(
        not v["valid"] or v != previous[k] for k, v in results.items()
    ):
        raise ValueError("repair controls")
    compare("layout-controls.json", layout.controls())
    subprocess.run([sys.executable, str(root / "tools/replay.py")], check=True)


if __name__ == "__main__":
    main()

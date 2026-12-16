"""Unmodified SiliconBench case verification under the local isolated worker."""

import json
import shutil
import tempfile
from pathlib import Path
import box

TASK = Path("vault/v3/si/tasks/case_0013")
RTL = "code/axi_dmac_reset_manager.v"


def prepare(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    shutil.copy(TASK / "instruction.md", path)
    shutil.copytree(TASK / "environment/public", path / "public", dirs_exist_ok=True)


def native(candidate):
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        shutil.copytree(TASK / "environment/public", stage / "public")
        if candidate is not None:
            shutil.copyfile(candidate, stage / "public" / RTL)
        # Only mount the submitted tree, public baseline and upstream verifier.
        run = box.run(
            [
                "bash",
                "-ec",
                """
        iverilog -V > /tmp/iv 2>&1
        grep -q 'version 13.0' /tmp/iv
        mkdir -p /tmp/eda/iverilog-v13/bin
        ln -s "$(command -v iverilog)" /tmp/eda/iverilog-v13/bin/
        ln -s "$(command -v vvp)" /tmp/eda/iverilog-v13/bin/
        export SILICONBENCH_TOOLS=/tmp/eda
        bash /case/tests/test.sh /work/public /tmp/log >/tmp/traces
        cat /tmp/log/reward.json
        """,
            ],
            stage,
            leaf=False,
            timeout=110,
            mounts=[
                (TASK / "tests", "/case/tests"),
                (TASK / "environment/public", "/case/environment/public"),
            ],
        )
        if run.returncode:
            raise RuntimeError("Icarus 13.0/verifier unavailable " + run.stderr[:350])
        result = json.loads(run.stdout)
        seeds = result.get("seed_results", [])
        if (
            any(x["verdict"] == "ERROR" for x in seeds)
            or result.get("stage") == "grader_error"
        ):
            raise RuntimeError(result)
        if result["reward"] and (
            len(seeds) != 2 or any(x["verdict"] != "PASS" for x in seeds)
        ):
            raise ValueError("incomplete seed report")
        return result


def grade(path):
    starter = native(None)
    positive = native(TASK / "solution/gold" / RTL)
    if starter["reward"] != 0 or positive["reward"] != 1:
        raise RuntimeError(("control failure", starter, positive))
    return dict(starter=starter, positive=positive, submission=native(path))

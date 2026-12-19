"""Additional tests by patch, not additional fixes. Execute checked public LiteDRAM sources only."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from v6 import rd
from v7.engineering import lite_controls
from v11.core import read, require

# Do not apply unrelated neighbouring upstream fixes. In particular, issue 446
# changes sixteen files in the snapshot diff. Only test its refresh logic here.
CORE = {
    "446": ["core/refresher.py"],
    "455": ["core/multiplexer.py"],
    "491": ["core/multiplexer.py"],
}


def suite(number):
    final = rd.source(number, "final")
    key = str(number)
    entry = read(rd.ROOT)[key]
    changed = CORE.get(key, entry["changed"])
    module = "test.test_" + rd.MODULES[number]
    extras = {
        481: [
            "TestInit.test_ddr2_write_recovery",
            "TestInit.test_ddr3_write_recovery",
            "TestInit.test_ddr3_electrical_settings",
        ],
        475: [
            "TestAXI.test_axi2native_b_backpressure",
            "TestAXI.test_axi2native_rmw_w_before_aw",
        ],
        491: [
            "TestMultiplexer.test_cas_tccd",
            "TestMultiplexer.test_refresh_requires_gnt",
            "TestMultiplexer.test_fsm_anti_starvation",
        ],
        460: ["TestGENSDRPHY.test_settings", "TestGENSDRPHY.test_half_rate_commands"],
    }
    targets = [module + "." + t for t in rd.CASES[number] + extras.get(number, [])]
    with tempfile.TemporaryDirectory() as temp:
        d = Path(temp)
        shutil.copytree(final / "test", d / "test")
        shutil.copytree(rd.source(number, "base") / "litedram", d / "litedram")

        def run():
            p = subprocess.run(
                [sys.executable, "-B", "-m", "unittest", "-v", *targets],
                cwd=d,
                timeout=180,
                check=False,
                capture_output=True,
                text=True,
                env={"PATH": os.environ["PATH"], "HOME": temp, "PYTHONHASHSEED": "0"},
            )
            count = re.search(r"Ran (\d+) tests? in", p.stderr)
            if (
                count is None
                or p.returncode not in (0, 1)
                or "ModuleNotFoundError" in p.stderr
                or "ImportError:" in p.stderr
            ):
                raise RuntimeError(p.stderr[:3000])
            return {
                "tests": int(count[1]),
                "failed": sorted(
                    re.findall(r"^(?:FAIL|ERROR): (\w+)", p.stderr, re.MULTILINE)
                ),
                "skipped": p.stderr.count(" ... skipped "),
                "passed": p.returncode == 0,
            }

        before = run()
        for f in changed:
            rel = Path("litedram") / f
            require(rel.suffix == ".py")
            shutil.copyfile(final / rel, d / rel)
        after = run()
        return {"before": before, "after": after, "files": changed}


def replay():
    locked = read("results/v7/litedram.json")
    require(lite_controls() == locked)
    results = {str(n): suite(n) for n in rd.CASES}
    return {
        "replayed_six": True,
        "independent_repos": 1,
        "new_fixes": 0,
        "prior": sum(r["base"]["tests"] for r in locked.values()),
        "expanded": results,
        "expanded_total": sum(r["before"]["tests"] for r in results.values()),
    }


def expanded_environment():
    """Observe wider module compatibility separately from the portable subset."""
    result = {}
    for n in (460, 481):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for f in ("test", "litedram"):
                shutil.copytree(rd.source(n, "final") / f, d / f)
            p = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "unittest",
                    "-v",
                    "test.test_" + rd.MODULES[n],
                ],
                cwd=d,
                timeout=60,
                capture_output=True,
                text=True,
                check=False,
                env={"PATH": os.environ["PATH"], "HOME": t, "PYTHONHASHSEED": "0"},
            )
            count = re.search(r"Ran (\d+) tests? in", p.stderr)
            require(count and p.returncode in (0, 1))
            result[str(n)] = {
                "tests": int(count[1]),
                "skipped": p.stderr.count(" ... skipped "),
                "errors": sorted(re.findall(r"^ERROR: (\w+)", p.stderr, re.MULTILINE)),
                "fails": sorted(re.findall(r"^FAIL: (\w+)", p.stderr, re.MULTILINE)),
                "clock_name_errors": p.stderr.count(
                    "ValueError: Cannot extract clock domain name"
                ),
                "liteeth_errors": p.stderr.count(
                    "ModuleNotFoundError: No module named 'liteeth'"
                ),
                "passed": p.returncode == 0 and " ... skipped " not in p.stderr,
            }
    return result


if __name__ == "__main__":
    from v11.core import output

    output(expanded_environment())

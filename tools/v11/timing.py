"""B062 upstream RTL/wrappers/SDC, local SAT and mapped STA. Not post-route STA."""

import re, subprocess, tempfile
from pathlib import Path
from v11.core import V, read, digest, output

DESIGNS = "width_8to16 serial2parallel gray addr_calcu addr_calcu_pipe accu traffic_light adder_pipe_64bit".split()
LIB = V / "B057/Digital_lib/Nangate45/lib/NangateOpenCellLibrary_typical.lib"


def call(cmd, cwd):
    p = subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=40,
        text=True,
    )
    if p.returncode or re.search(r"^(Error|ERROR):", p.stdout, re.M):
        raise RuntimeError(p.stdout[-1200:])
    return p.stdout


def check(base, top):
    cfg = read(base / "sta/config.default.json")
    sdc = base / "sta/pnr.sdc"
    script = (base / "verif/config.sby").read_text()
    depth = int(re.search(r"depth\s+(\d+)", script)[1])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        wrapper = (base / "verif/wrapper.sv").read_text()

        def proof(negative, steps=depth):
            # Fail every assertion when its guard is reachable.
            body = (
                re.sub(r"\bassert\s*\(", "assert(1'b0 && ", wrapper)
                if negative
                else wrapper
            )
            (path / "wrapper.sv").write_text(body)
            cmd = f"read -formal -sv {base.resolve()}/suboptimal.v {base.resolve()}/optimized.v wrapper.sv; prep -top wrapper -flatten; memory_map; async2sync; chformal -lower; opt_clean; sat -seq {steps} -set-assumes -prove-asserts -timeout 20"
            log = call(["yosys", "-p", cmd], path)
            if "no model found: SUCCESS!" in log:
                return "pass"
            if "model found: FAIL!" in log:
                return "counterexample"
            return "unresolved"

        def mapped(variant):
            name = top + ("_optimized" if variant == "optimized" else "")
            lib = LIB.resolve()
            cmd = f"read_verilog -sv {base.resolve()}/{variant}.v; synth -top {name} -flatten -noabc; dfflibmap -liberty {lib}; abc -exe yosys-abc -liberty {lib}; clean; write_verilog -noattr -noexpr -nodec mapped.v"
            call(["yosys", "-p", cmd], path)
            env = "\n".join(
                f"set ::env({k}) {cfg[k]}"
                for k in ["CLOCK_PERIOD", "CLOCK_PORT", "CLOCK_UNCERTAINTY_CONSTRAINT"]
            )
            (path / "clock.tcl").write_text(f"""read_liberty {lib}
read_verilog mapped.v
link_design {name}
{env}
source {sdc.resolve()}
check_setup -verbose
report_checks -path_delay max -digits 5
report_worst_slack -max -digits 5
report_tns -max -digits 5
""")
            log = call(["sta", "-no_init", "-exit", "clock.tcl"], path)
            m = re.search(r"worst slack(?: max)?\s+(-?[\d.]+)", log)
            t = re.search(r"tns(?: max)?\s+(-?[\d.]+)", log)
            if not (m and t and "Startpoint:" in log):
                raise RuntimeError(log[-700:])
            return dict(
                slack_ns=float(m[1]),
                tns_ns=float(t[1]),
                warnings=[l.strip() for l in log.splitlines() if "Warning:" in l],
            )

        return dict(
            depth=depth,
            sdc=digest(sdc),
            formal=proof(False),
            guard_control=proof(True),
            period_ns=cfg["CLOCK_PERIOD"],
            extended=proof(False, depth + 2),
            extended_control=proof(True, depth + 2),
            suboptimal=mapped("suboptimal"),
            optimized=mapped("optimized"),
        )


def replay():
    rows = {k: check(V / "B062/dataset" / k, k) for k in DESIGNS}
    return dict(
        rows=rows,
        liberty=digest(LIB),
        bounded=sum(
            t["formal"] == "pass" and t["guard_control"] == "counterexample"
            for t in rows.values()
        ),
        improved=sum(
            t["optimized"]["slack_ns"] > t["suboptimal"]["slack_ns"]
            for t in rows.values()
        ),
    )


if __name__ == "__main__":
    output(replay())

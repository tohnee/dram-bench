"""Adapter executed as a subprocess in two SHA-256-pinned, extracted source trees."""

import ast
import hashlib
import json
import re
import resource
import shutil
import subprocess
import sys
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def crg_cases(base):
    for spec in sorted(base.glob("**/workflow_output/*_generated.spec")):
        case = spec.name.removesuffix("_generated.spec")
        design = spec.parents[1]
        if design.name in ("area_opt", "perf_opt"):
            # Alias directories. Check the copies before removing from the denominator.
            other = design.parent / case
            for f in [
                *design.rglob("*.v"),
                spec,
                spec.with_name(case + "_generated_tb.sv"),
            ]:
                if sha(f) != sha(other / f.relative_to(design)):
                    raise ValueError(f.name)
            continue
        rtl = design / "rtl" if (design / "rtl").is_dir() else design
        files = sorted(rtl.rglob("*.v"), key=lambda f: (f.parent != rtl, f.name))
        stem = case if case != "ac97_ctrl" else "ac97"
        unit = rtl / (stem + "_top.v")
        top = re.search(
            r"^\s*module\s+(\w+)", unit.read_text(errors="ignore"), re.MULTILINE
        )[1]
        tb = spec.with_name(case + "_generated_tb.sv")
        sdcs = [
            spec.with_name(case + "_generated" + suffix + ".sdc")
            for suffix in ("", "_m")
        ]
        yield case, files, top, tb, sdcs, spec


def compile_rtl(files, top, tb=None):
    args = [
        "iverilog",
        "-g2012" if tb else "-g2005",
        "-tnull",
        "-I",
        files[0].parent,
        "-s",
        top,
        *files,
    ]
    if tb:
        args.append(tb)
    p = subprocess.run(args, check=False, capture_output=True, text=True, timeout=35)
    return p.returncode == 0


def controller_netlist(rtl, root):
    """Only constant local constraints are executed. Never source an arbitrary input SDC."""
    lib = Path(sys.argv[1])
    path = rtl.resolve()
    synth = f'read_verilog -I{path} {path}/*.v; synth -top mc_top -noabc; dfflibmap -liberty "{lib}"; abc -exe yosys-abc -liberty "{lib}"; clean; write_verilog -noattr -noexpr -nodec mapped.v'
    y = subprocess.run(
        ["yosys", "-q", "-p", synth],
        cwd=root,
        text=True,
        capture_output=True,
        timeout=90,
        check=True,
    )
    rows = []
    for divisor in (4, 3):
        script = f"""read_liberty {{{lib}}}
read_verilog mapped.v
link_design mc_top
create_clock -name master -period 10 [get_ports clk_i]
create_generated_clock -name MC -source [get_ports clk_i] -divide_by 2 [get_pins u_crg/mc_clk_o]
create_generated_clock -name WB -source [get_ports clk_i] -divide_by {divisor} [get_pins u_crg/wb_clk_o]
report_checks -path_delay max
puts "OBS [llength [all_registers]] [llength [all_registers -clock master]] [llength [all_registers -clock MC]] [llength [all_registers -clock WB]]"
puts "WAVE [get_property [get_clocks MC] period] [get_property [get_clocks WB] period]"
exit
"""
        (root / "clock.tcl").write_text(script)
        q = subprocess.run(
            ["sta", "-no_init", "-exit", "clock.tcl"],
            cwd=root,
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        )
        if "Error:" in q.stdout + q.stderr:
            raise ValueError("clock readback failed")
        rows.append(
            {
                "registers": list(
                    map(int, re.search(r"OBS ([0-9 ]+)", q.stdout)[1].split())
                ),
                "ns": list(
                    map(float, re.search(r"WAVE ([0-9. ]+)", q.stdout)[1].split())
                ),
                "warnings": (q.stdout + q.stderr).count("Warning:"),
            }
        )
    return {"rows": rows, "latch_warning": "Emulating async reset latch" in y.stderr}


def measure(bench, truth):
    out = {}
    for case, files, top, tb, sdcs, spec in crg_cases(bench):
        print("SDCBench", case, file=sys.stderr, flush=True)
        texts = [s.read_text(errors="ignore") for s in sdcs]
        objs = sorted(
            {
                x
                for t in texts
                for typ, x in truth.objs(t)
                if typ in ("ports", "pins", "nets") and "*" not in x
            }
        )
        # Data names only. Never execute an upstream timing script or a candidate Tcl.
        root = Path("run") / case
        r = {
            "source": str(spec.parent.relative_to(bench)),
            "top": top,
            "rtl": len(files),
            "fingerprints": {f.name: sha(f) for f in [spec, tb, *files, *sdcs]},
            "elaborated": compile_rtl(files, top),
            "tb_elaborated": compile_rtl(
                files,
                re.search(r"^\s*module\s+(\w+)", tb.read_text(), re.MULTILINE)[1],
                tb,
            ),
        }
        if case in out or len(r["fingerprints"]) != 4 + len(files):
            raise ValueError(case)
        out[case] = r
        crg = next(f for f in files if f.name.endswith("_crg.v"))
        ports = re.findall(
            r"^\s*(?:input|output)\s+(?:(?:reg|wire)\s+)?(\w+)",
            crg.read_text(),
            re.MULTILINE,
        )
        master = ports[0]
        one = truth.truth(
            [crg], crg.stem, ports, root / "cg", master=master, cycles=400, sv=False
        )
        clocks = {
            k: x["wave"]["period"]
            for k, x in one["objects"].items()
            if k != master and x["wave"] and x["wave"].get("period")
        }
        line = f"create_clock -name clk -period 4 [get_ports {master}]"
        model = [line] + [
            f"create_generated_clock -name G{i} -source [get_ports {master}] -divide_by {int(n)} [get_ports {k}]"
            for i, (k, n) in enumerate(clocks.items())
        ]

        def rate(lines, one=one):
            return truth.reward(one, "\n".join(lines))

        r["crg"] = {
            "name": crg.stem,
            "master": master,
            "periods": clocks,
            "observation": rate(model),
            "duplicate": rate([*model, line]),
            "wrong_divider": rate(
                [
                    line,
                    *[
                        re.sub(r"-divide_by \d+", "-divide_by 999", x)
                        for x in model[1:]
                    ],
                ]
            ),
        }
        try:
            ref = truth.truth(
                files, top, objs, root, incdirs=[files[0].parent], cycles=400, sv=False
            )
        except RuntimeError as ex:
            print("fail", case, str(ex)[-235:], file=sys.stderr)
            r["status"] = "elaboration_failed"
            continue
        r.update(
            status="observed",
            domains=len(ref["domains"]),
            master=ref["master"],
            waves={
                o: w["wave"]
                for o, w in ref["objects"].items()
                if w["wave"] and w["wave"].get("period")
            },
        )
        if not r["waves"]:
            r["status"] = "missing_wave"
            continue
        r["scores"] = [truth.reward(ref, t) for t in texts]
        if case == "mc":
            r["mapped"] = controller_netlist(files[0].parent, root)
            r["control"] = truth.reward(
                ref, texts[1].replace("-divide_by 4", "-divide_by 3")
            )
    return out


def state_score(source, trials):
    """Import the scorer library and only the normalization function from its auto-running CLI."""
    from ecat.sdc_complex import compare_fields, parse_snapshot

    script = source / "scripts/score_sdc_state_canonical_v1739.py"
    tree = ast.parse(script.read_text())
    tree.body = [
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "merge_fp"
    ]
    ctx = {"re": re}
    exec(compile(tree, str(script), "exec"), ctx)  # noqa: S102 - pinned single function only

    def parse(trial):
        merged, n = ctx["merge_fp"]("\n".join(trial["sdc"]))
        return parse_snapshot(merged, exported=True), n

    ref, _ = parse(trials["base"])
    out = {}
    for k, t in trials.items():
        cand, n = parse(t)
        score = compare_fields(ref, cand)
        out[k] = [score["status"], score["critical_failure"], n]
    return out


def main():
    source = next(Path(".").glob("SDC_automation-*"))
    sys.path.insert(0, str(source.resolve()))
    from ecat import sdc_rtl_truth_v1709 as truth

    truth.OSS = Path(shutil.which("yosys")).parent
    if sys.platform == "darwin":
        # Darwin rejects RLIMIT_AS in the 2026 Linux tool harness.
        truth._limit = lambda: resource.setrlimit(resource.RLIMIT_CPU, (90, 90))
    original = truth._yosys
    truth._yosys = lambda script, timeout=600: original(
        script, timeout=min(timeout, 8 if "run/usb_phy/" in script else 90)
    )
    bench = next(Path(".").glob("LLM4DC-*/bench_crg/iwls_crg_m"))
    req = json.load(sys.stdin)
    print(json.dumps(state_score(source, req) if req else measure(bench, truth)))


if __name__ == "__main__":
    main()

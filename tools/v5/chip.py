"""External evidence audit and separate, original DRAM bank-arbiter flow control."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import box

VAULT = ROOT / "vault/v5/chip"
LOCK = ROOT / "data/v5/chip-lock.json"
RESULT = ROOT / "results/v5/chip.json"
PDK = ROOT / "vault/v3/si/environments/pdk/Nangate45"


def sha(p):
    with p.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def audit_board(raw, method, board):
    """Read the pinned public JavaScript as strictly validated data. Never run it."""
    board = " ".join(re.sub("<[^>]*>", " ", board).split())
    method = " ".join(re.sub("<[^>]*>", " ", method).split())
    if not all(
        x in board
        for x in [
            "all 20 tasks with OpenCode",
            "72-hour limit per task",
            "mean over the 20 tasks",
            "passes functional verification and produces a clean GDS",
        ]
    ) or not all(
        x in method for x in ["hidden VIP", "routability, hold timing, and DRC"]
    ):
        raise ValueError("method changed")
    prefix = "window.BACB_LEADERBOARD=["
    raw = raw.strip()
    if not raw.startswith(prefix) or not raw.endswith("];"):
        raise ValueError("unrecognized data envelope")
    rows = raw[len(prefix) : -2].split("},{")
    names = set()
    zeros = estimates = 0
    for i, r in enumerate(rows):
        r = ("{" if i else "") + r + ("}" if i < len(rows) - 1 else "")
        m = re.fullmatch(
            r'\{model:"([^"\\{}]+)",score:([0-9]+(?:\.[0-9]+)?|\.[0-9]+),passed:(\d+),cost:(\d+)(,est:!0)?\}',
            r,
        )
        if not m:
            raise ValueError("row schema changed")
        name, score, passed, _cost, est = m.groups()
        if (
            name in names
            or not name.strip()
            or int(passed) > 20
            or (int(passed) == 0 and float(score) != 0)
            or not 0 <= float(score) <= min(100, 5 * int(passed) + 0.05)
        ):
            raise ValueError("invalid name, score or gate count")
        names.add(name)
        zeros += int(passed) == 0
        estimates += bool(est)
    return {
        "aggregate_rows": len(names),
        "estimated_cost_rows": estimates,
        "zero_pass_rows": zeros,
        "task_count": 20,
        "hours_per_task": 72,
        "harness": "OpenCode",
        "per_task_results_available": False,
        "official_score": None,
        "official_tasks_run": 0,
    }


# Public deterministic control, not an anonymous model submission.
DUT = """module bank_pick(input urgent, input [1:0] rr, input [3:0] req, ready, hit,
                  output reg [3:0] grant);
  wire [3:0] valid_req = req & ready;
  wire [3:0] pool = |(valid_req & hit) ? (valid_req & hit) : valid_req;
  integer k;
  always @* begin
    grant = 0;
    for (k=3; k>=0; k=k-1)
      if (!urgent && pool[(rr+k)%4]) grant = 4'b1 << ((rr+k)%4);
  end
endmodule
"""
N = 1 << 15
TB = """module tb;
  reg [14:0] v;
  reg [3:0] gold[0:32767];
  wire [3:0] g;
  bank_pick dut(.urgent(v[14]),.rr(v[13:12]),.req(v[11:8]),.ready(v[7:4]),.hit(v[3:0]),.grant(g));
  integer i,errors;
  initial begin
    $readmemh("/work/expected",gold);
    errors=0;
    for(i=0;i<32768;i=i+1) begin
      v=i; #1;
      if(g!==gold[i]) errors=errors+1;
    end
    $display("CHECKED=%0d ERRORS=%0d", i,errors);
  end
endmodule
"""


def reference(v):
    if v >> 14:
        return 0
    rr, req, ready, hit = (v >> 12) & 3, (v >> 8) & 15, (v >> 4) & 15, v & 15
    return min(
        (b for b in [1, 2, 4, 8] if req & ready & b),
        key=lambda b: (not (b & hit), (b.bit_length() - 1 - rr) % 4),
        default=0,
    )


ROUTE = """read_lef /pdk/lef/NangateOpenCellLibrary.tech.lef
read_lef /pdk/lef/NangateOpenCellLibrary.macro.mod.lef
read_liberty /cells.lib
read_verilog /tmp/gates.v
link_design bank_pick
initialize_floorplan -die_area {0 0 40 40} -core_area {2 2 38 38} -site FreePDK45_38x28_10R_NP_162NW_34O
make_tracks
set_routing_layers -signal metal2-metal9
place_pins -hor_layers metal3 -ver_layers metal4
set_wire_rc -signal -layer metal3
global_placement -density 0.35
detailed_placement
check_placement -verbose
global_route
detailed_route -output_drc /tmp/drc.rpt -droute_end_iter 12
write_def /tmp/unfilled.def
filler_placement {FILLCELL_X32 FILLCELL_X16 FILLCELL_X8 FILLCELL_X4 FILLCELL_X2 FILLCELL_X1}
check_placement -verbose
write_def /tmp/bank_pick.def
puts "ROUTE_DONE [design_is_routed]"
"""
TIMING = """read_liberty /cells.lib
read_verilog /tmp/gates.v
link_design bank_pick
set_input_transition 0.02 [all_inputs]
set_load 10 [all_outputs]
set_max_delay $::env(MAXNS) -from [all_inputs] -to [all_outputs]
report_checks -path_delay max -digits 5
"""
STREAM = """import sys
import klayout.db as db
tech = db.Technology()
tech.load('/p/FreePDK45.lyt')
options = tech.load_layout_options
config = options.lefdef_config
config.dbu = 0.0005
config.lef_files = ['/pdk/lef/NangateOpenCellLibrary.tech.lef','/pdk/lef/NangateOpenCellLibrary.macro.mod.lef']
options.lefdef_config=config
layout=db.Layout()
layout.read(sys.argv[1]+'.def',options)
top=layout.cell('bank_pick')
masters = {i.cell.name for i in top.each_inst() if not i.cell.name.startswith('VIA_')}
std=db.Layout()
std.read('/p/NangateOpenCellLibrary.gds')
for name in masters:
    dst=layout.cell(name)
    dst.clear()
    dst.copy_tree(std.cell(name))
print('DBU',layout.dbu,layout.cell('bank_pick').bbox())
gds=db.Layout()
gds.dbu=layout.dbu
gds.create_cell('bank_pick').copy_tree(layout.cell('bank_pick'))
gds.write('control.gds')
verify=db.Layout()
verify.read('control.gds')
cell=verify.top_cell()
if cell.name!='bank_pick' or any(verify.cell(name).is_empty() for name in masters):
    raise ValueError("missing cell")
print('GDS_MASTERS=%d REGIONS=%d'%(len(masters),sum(not db.Region(cell.begin_shapes_rec(verify.layer(layer,0))).is_empty() for layer in [11,13,15,17])))

if abs(verify.dbu*cell.bbox().width()-40)>0.5 or abs(verify.dbu*cell.bbox().height()-40)>0.5:
    raise ValueError("invalid die extent")
if sys.argv[1]=='unfilled':
    verify.write('unfilled.gds')
    sys.exit(0)
cell.shapes(verify.layer(11,0)).insert(db.DBox(0.60,0.60,0.62,0.85))
verify.write('negative.gds')
"""
RUN_DRC = """import sys
import json
import klayout.rdb as r
import klayout.db as db
print('KLAYOUT='+db.__version__)
sys.path.insert(0, '/p')
import klayout_drc as engine
impl=engine.load_deck('/p/drc.py')
deck=engine.Deck(sys.argv[1]+'.gds','checks.lyrdb',impl.DESCRIPTION,mode=impl.MODE,threads=1)
impl.drc(deck)
deck.write()
d=r.ReportDatabase('test')
d.load('checks.lyrdb')
print('MARKERS='+json.dumps([sys.argv[1],d.num_items(),sorted({d.category_by_id(i.category_id()).name() for i in d.each_item()})]))
"""
FLOW = """cd /tmp
for src in /work/dut.v /work/mut.v; do
  iverilog -g2012 -s tb -o sim "$src" /work/tb.v
  vvp sim
done
yosys -p 'read_verilog -sv /work/dut.v; synth -top bank_pick -noabc; check -assert; abc -exe /pkg/usr/bin/berkeley-abc -liberty /cells.lib; clean -purge; stat -liberty /cells.lib; write_verilog -noattr -noexpr /tmp/gates.v' > synth.log
grep "Chip area" synth.log
yosys -q -p 'read_liberty -ignore_miss_func /cells.lib; write_verilog -noattr /tmp/simcells.v'
iverilog -g2012 -s tb -o sim gates.v simcells.v /work/tb.v
vvp sim
for delay in 2.0 0.001; do
  MAXNS=$delay sta -no_init -exit /work/time.tcl
done
export LD_LIBRARY_PATH=/pkg/usr/lib/x86_64-linux-gnu:/pkg/opt/or-tools/lib
OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 /pkg/usr/bin/openroad -no_init -exit -threads 2 /work/place.tcl
wc -c drc.rpt bank_pick.def
/usr/bin/python3 /work/stream.py unfilled
/usr/bin/python3 /work/stream.py bank_pick
for file in unfilled control negative; do
  timeout 50 /usr/bin/python3 -u /work/rules.py "$file"
done
"""


def run_flow(pkg):
    os.environ.setdefault("BENCH_EDA", str(ROOT / "vault/v3/tools/usr"))
    os.environ.setdefault("BENCH_DEPS", str(ROOT / "vault/deps"))
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        for name, body in {
            "stream.py": STREAM,
            "rules.py": RUN_DRC,
            "dut.v": DUT,
            "mut.v": DUT.replace("!urgent && ", ""),
            "tb.v": TB,
            "expected": "".join(f"{reference(v):x}\n" for v in range(N)),
            "time.tcl": TIMING,
            "place.tcl": ROUTE,
        }.items():
            (d / name).write_text(body)
        res = box.run(
            ["bash", "-euc", FLOW],
            d,
            leaf=False,
            timeout=200,
            mounts=[
                (VAULT / f, "/p/" + f)
                for f in [
                    "drc.py",
                    "klayout_drc.py",
                    "FreePDK45.lyt",
                    "NangateOpenCellLibrary.gds",
                ]
            ]
            + [
                (pkg, "/pkg"),
                (PDK, "/pdk"),
                (PDK / "lib/NangateOpenCellLibrary_typical.lib", "/cells.lib"),
            ],
        )
        if res.returncode:
            raise ValueError(res.stdout[-750:] + res.stderr[-800:])
        return res.stdout


def assets(group, fetch=False):
    lock = json.loads(LOCK.read_text())
    for name, meta in lock["files"].items():
        if group != meta["group"]:
            continue
        path = VAULT / name
        if (
            Path(name).name != name
            or path.is_symlink()
            or not meta["url"].startswith("https://")
        ):
            raise ValueError("invalid resource")

        def valid(file, meta=meta):
            return (
                file.is_file()
                and file.stat().st_size == meta["bytes"]
                and sha(file) == meta["sha256"]
            )

        if fetch and not path.exists():
            VAULT.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=VAULT) as td:
                temp = Path(td) / "download"
                subprocess.run(
                    [
                        "curl",
                        "--fail",
                        "--silent",
                        "--show-error",
                        "--proto",
                        "=https",
                        "--proto-redir",
                        "=https",
                        "--retry",
                        "2",
                        "--location",
                        "--max-time",
                        "300",
                        "--max-filesize",
                        str(meta["bytes"]),
                        "-o",
                        str(temp),
                        meta["url"],
                    ],
                    check=True,
                )
                if not valid(temp):
                    raise ValueError(f"upstream drift: {name}")
                temp.replace(path)
        if not valid(path):
            raise ValueError(f"missing or changed: {name}")
    return lock


def evidence():
    assets("evidence")
    return audit_board(
        *[
            (VAULT / name).read_text()
            for name in [
                "board.js",
                "build-a-chip-bench.html",
                "build-a-chip-bench-leaderboard.html",
            ]
        ]
    )


def control():
    lock = assets("control")
    for name, digest in lock["v3_siliconbench"].items():
        if sha(PDK / name) != digest:
            raise ValueError("PDK drift")
    eda = Path(os.environ.get("BENCH_EDA", ROOT / "vault/v3/tools/usr"))
    for name, digest in lock["v3_tools"].items():
        if sha(eda / "bin" / name) != digest:
            raise ValueError("V3 binary drift")
    with tempfile.TemporaryDirectory() as td:
        for name in lock["files"]:
            if name.endswith(".deb"):
                subprocess.run(
                    ["dpkg-deb", "--extract", str(VAULT / name), td], check=True
                )
        log = run_flow(Path(td))
        (VAULT / "control.log").write_text(log)
        if re.findall(r"(?m)^KLAYOUT=(.*)$", log) != [lock["klayout"]] * 3:
            raise ValueError("KLayout version drift")
        return parse_flow(log)


def parse_flow(log):
    def first(pattern):
        matches = re.findall(pattern, log)
        if len(matches) != 1:
            raise ValueError("missing or duplicate output: " + pattern)
        return matches[0]

    if re.search(r"(?im)^(?:error:|\[error |fatal:)", log):
        raise ValueError("flow error")
    counts = re.findall(r"CHECKED=(\d+) ERRORS=(\d+)", log)
    if counts != [(str(N), "0"), (str(N), "11200"), (str(N), "0")]:
        raise ValueError("reference, mutation or gate simulation failed")
    timing = re.findall(r"(-?[0-9.]+)\s+slack \((MET|VIOLATED)\)", log)
    if (
        len(timing) != 2
        or [t[1] for t in timing] != ["MET", "VIOLATED"]
        or not float(timing[1][0]) < 0 < float(timing[0][0])
    ):
        raise ValueError("STA discrimination failed")
    errors = re.findall(r"Number of violations = (\d+)", log)
    if (
        not errors
        or errors[-1] != "0"
        or first(r"ROUTE_DONE (\d+)") != "1"
        or first(r"\s(\d+) drc.rpt") != "0"
    ):
        raise ValueError("routing evidence missing or failed")
    masters = re.findall(r"GDS_MASTERS=(\d+) REGIONS=(\d+)", log)
    if (
        len(masters) != 2
        or not int(masters[1][0]) > int(masters[0][0]) > 0
        or any(int(v[1]) < 3 for v in masters)
    ):
        raise ValueError("GDS control missing masters or metal")
    checks = [json.loads(line) for line in re.findall(r"(?m)^MARKERS=(.*)$", log)]
    if checks != [
        ["unfilled", 1, ["WELL.4"]],
        ["control", 0, []],
        ["negative", 1, ["METAL1.1"]],
    ]:
        raise ValueError("independent DRC regression, examine all three reports")
    for phase in ("FEOL", "BEOL", "Off-grid", "ANTENNA"):
        if log.count(phase + " checks") != 3:
            raise ValueError("incomplete rule deck")
    return {
        "identity": "DRAM-ProBench original public engineering control",
        "model_id": None,
        "score": None,
        "production_signoff": False,
        "design": "bank_pick",
        "vectors_per_variant": N,
        "rtl_errors": 0,
        "missing_refresh_block_errors": 11200,
        "gate_errors": 0,
        "klayout": json.loads(LOCK.read_text())["klayout"],
        "pre_route_max_path_ns": {
            "2.0_budget_slack": float(timing[0][0]),
            "0.001_budget_slack": float(timing[1][0]),
        },
        "mapped_area_um2": float(first(r"Chip area for module [^:]+: ([\d.]+)")),
        "logic_cells": int(first(r"Total cells:\s+(\d+)")),
        "openroad": first(r"(?m)^OpenROAD (\S+)"),
        "route_drc_markers": int(errors[-1]),
        "fillers": int(first(r"Placed (\d+) filler instances")),
        "gds_masters_before_after": [int(v[0]) for v in masters],
        "independent_klayout_drc": {
            name: {"count": n, "rules": categories} for name, n, categories in checks
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["fetch", "fetch-control", "evidence", "control", "run"]
    )
    args = parser.parse_args()
    if args.action.startswith("fetch"):
        groups = (
            ["control"] if args.action == "fetch-control" else ["control", "evidence"]
        )
        for g in groups:
            assets(g, True)
        print("Verified: " + ", ".join(groups))
        return
    if args.action == "evidence":
        result = evidence()
    elif args.action == "control":
        result = control()
    else:
        result = {
            "as_of": json.loads(LOCK.read_text())["as_of"],
            "lock_sha256": sha(LOCK),
            "script_sha256": sha(Path(__file__)),
            "build_a_chip_bench": evidence(),
            "separate_open_control": control(),
        }
        RESULT.parent.mkdir(exist_ok=True, parents=True)
        RESULT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""High-priority public slices. Only hash-checked artifacts feed native tools."""

import io
import itertools
import json
import math
import os
import random
import re
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from v3 import sources
from v5 import cvdp, dram_native

from .external import asset, digest, read, require, sha


def fetch():
    for row in sources.records("catalog"):
        if "OpenRAM/cases/" not in row["path"] and row["path"] != "midata/tasks.jsonl":
            continue
        path = sources.ROOT / row["path"]
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "3",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    row["url"],
                    "-o",
                    path,
                ],
                check=True,
            )
        require(sources.sha(path) == row["sha256"])
    for rec in cvdp.assets():
        if rec[0].name == "cvdp_v1.1.0_nonagentic_code_generation_no_commercial.jsonl":
            cvdp.fetch_one(rec)


def model():
    return {
        "ACT>RD": ["tRCD", 0],
        "ACT>WR": ["tRCD", 0],
        "ACT>PRE": ["tRAS", 0],
        "REF>ACT": ["tRFC", 0],
    }


def expected_windows():
    # Development fixtures from the pinned DRAMBench profiles plus controlled parameter changes.
    profiles = read(dram_native.LOCK)["profiles"]
    rows = []
    for family in ("ddr3", "ddr4"):
        p = profiles[family]
        for change in (0, 2, 5):
            params = {
                "tRCD": p["act_rd"] + change,
                "tRAS": p["act_pre"] + change,
                "tRFC": p["refresh_act"] + change,
            }
            rows.append(
                {
                    "device": family,
                    "delta": change,
                    "params": params,
                    "edges": dict(
                        zip(
                            model(),
                            [
                                p["act_rd"] + change,
                                p["act_wr"] + change,
                                p["act_pre"] + change,
                                p["refresh_act"] + change,
                            ],
                        )
                    ),
                }
            )
    return rows


def device_grade(rules, rows):
    require(type(rules) == dict and set(rules) == set(model()))
    unsafe = reject = 0
    failed = set()
    for row in rows:
        for relation, expected in row["edges"].items():
            pair = rules[relation]
            require(type(pair) == list and len(pair) == 2)
            param, delta = pair
            require(param in row["params"] and type(delta) == int and abs(delta) <= 8)
            first = row["params"][param] + delta
            for t in (expected - 1, expected, expected + 1):
                if (t >= first) != (t >= expected):
                    unsafe += t < expected
                    reject += t >= expected
                    failed.add(relation)
    return {
        "points": len(rows) * 12,
        "unsafe": unsafe,
        "false_reject": reject,
        "mistakes": unsafe + reject,
        "failed": sorted(failed),
    }


def dram_run():
    import importlib
    from copy import deepcopy

    lock = read(dram_native.LOCK)
    archive = dram_native.check_archive(lock)
    rows = expected_windows()
    with tempfile.TemporaryDirectory() as t:
        with tarfile.open(archive) as z:
            z.extractall(t, filter="data")
        base = str(next(Path(t).glob("*/drampyml")).parent)
        sys.path.insert(0, base)
        try:
            for r in rows:
                family = r["device"]
                p = lock["profiles"][family]
                mod = importlib.import_module("drampyml.memspecs." + family)
                src = dict(getattr(mod, p["spec"]))
                for k, v in r["params"].items():
                    require(src[k] + r["delta"] == v)
                src.update(r["params"])
                src["tRC"] += r["delta"]
                net = (
                    importlib.import_module("drampyml.standards." + family)
                    .create_standard(src)
                    .petri_net
                )
                r["native"] = {}
                for relation, edge in r["edges"].items():
                    first, last = relation.split(">")
                    n = deepcopy(net)
                    dram_native.issue(n, p["refresh"] if first == "REF" else first, 0)
                    ids = dram_native.transitions(
                        n, p["pre"] if last == "PRE" else last
                    )
                    seen = []
                    for tick in range(edge - 1, edge + 2):
                        n.current_time = tick
                        seen.append(any(n.can_fire_transition(i) for i in ids))
                    r["native"][relation] = seen
                    if seen != [False, True, True]:
                        raise ValueError((r, relation, seen))
        finally:
            sys.path.remove(base)
    mutants = []
    for k in model():
        for d in (-1, 1):
            rules = model()
            rules[k][1] = d
            mutants.append(device_grade(rules, rows))
    return {"rows": rows, "control": device_grade(model(), rows), "mutants": mutants}


def memory_pass(name, m):
    limits = {
        "cell_6t": (["read0", "read1", "repeat0", "repeat1"], [], []),
        "sense_amp": (["high"], ["low"], ["decision_delay_fall"]),
        "write_driver": (
            ["bl_high", "br_high"],
            ["bl_low", "br_low"],
            ["data_delay_fall_br"],
        ),
    }
    hi, lo, delays = limits[name]
    try:
        return (
            all(math.isfinite(v) for v in m.values())
            and m["supply"] > 0
            and all(m[k] > (0.1 if name == "cell_6t" else 0.8) for k in hi)
            and all(m[k] < 0.2 for k in lo)
            and all(0 < m[k] < 1e-9 for k in delays)
            and (
                name != "write_driver"
                or all(0.4 < m[k] < 0.6 for k in ("z_bl", "z_br"))
            )
        )
    except (KeyError, TypeError):
        return False


def circuits():
    rows = {}
    for name in ("sense_amp", "cell_6t", "write_driver"):

        def material(f, name=name):
            path = "tasks/freepdk45/OpenRAM/cases/" + name + "/materials/" + f
            file = sources.ROOT / "icdata" / path
            require(
                sources.sha(file) == sources.LOCK["groups"]["icdata"]["files"][path][1]
            )
            return file.read_text()

        dut = material("circuit.spice")
        bench = material("testbench.spice").replace(
            "/workspace/support/tran_models/models_nom/", ""
        )
        for deg in (27, 85):
            for fault in (False, True):
                with tempfile.TemporaryDirectory() as tmp:
                    d = Path(tmp)
                    for m in (
                        "NMOS_VTG.inc",
                        "PMOS_VTG.inc",
                        "NMOS_VTL.inc",
                        "PMOS_VTL.inc",
                    ):
                        (d / m).write_bytes(asset("nom/" + m).read_bytes())
                    (d / "dut.spice").write_text(dut)
                    b = bench.replace(".temp 27", f".temp {deg}")
                    if fault:
                        b = b.replace("Vdd vdd 0 1", "Vdd vdd 0 0.25")
                    (d / "run.cir").write_text(b)
                    p = subprocess.run(
                        ["ngspice", "-n", "-b", "run.cir"],
                        cwd=d,
                        capture_output=True,
                        text=True,
                        timeout=35,
                        check=False,
                    )
                    if p.returncode or not (d / "waveform.raw").is_file():
                        raise RuntimeError((p.stderr + p.stdout)[-460:])
                    meas = {
                        k: float(v)
                        for k, v in re.findall(
                            r"(?m)^([a-z0-9_]+)\s+=\s+([-+e.\d]+)", p.stdout
                        )
                    }
                    rows[f"{name}/{deg}/" + ("brownout" if fault else "nominal")] = {
                        "passed": memory_pass(name, meas),
                        "meas": meas,
                    }
    return rows


def pattern(seed=341):
    # Inputs are fixed on falling edges. No access to state, counter or internal nets.
    rng = random.Random(seed)
    seq = []

    def add(phase, rd=0, wr=0):
        seq.append(
            [
                int(phase == "reset"),
                rd,
                wr,
                rng.randrange(65536),
                rng.randrange(65536),
                phase,
            ]
        )

    for _ in range(2):
        add("reset")
        for i in range(10):
            add("idle")
        for mode in ["read", "write", "read", "write", "write", "read"]:
            add("activate", int(mode == "read"), int(mode == "write"))
            add(mode)
            add("return")
        for i in range(1024):
            add("idle")
        add("refresh")
    return seq


def pinbench():
    seq = pattern()
    tb = """module checkpins;
reg clk,reset,read,write;reg [23:0] addr;reg [15:0] data_in,sdram_dq;
wire [15:0] data_out,dq_out;wire sdram_clk,sdram_cke,sdram_cs,sdram_ras,sdram_cas,sdram_we;
wire [12:0] sdram_addr;wire [1:0] sdram_ba;
sdram_controller controller(.*);
integer i,file,code;
initial begin
  clk=0; addr=0; file=$fopen("stim.txt","r");
  for(i=0;i<COUNT;i=i+1) begin
    code=$fscanf(file,"%d %d %d %d %d",reset,read,write,data_in,sdram_dq);
    #5 clk=1; #1;
    $display("PIN %b %b %h %h",sdram_cke,{sdram_cs,sdram_ras,sdram_cas,sdram_we},data_out,dq_out);
    #4 clk=0;
  end
  $finish;
end
endmodule
""".replace("COUNT", str(len(seq)))
    return tb, "".join(" ".join(map(str, r[:-1])) + "\n" for r in seq)


def check_trace(text):
    obs = [l.split()[1:] for l in text.splitlines() if l.startswith("PIN ")]
    seq = pattern()
    if len(obs) != len(seq):
        return {"passed": False, "error": "length", "ticks": len(obs)}
    faults = set()
    last = None
    for (_, rd, wr, di, dq, phase), (cke, pins, read_data, write_data) in zip(seq, obs):
        if cke != "1":
            faults.add("cke")
        if phase == "reset":
            last = None
        if phase == "activate" and pins[:3] != "111":
            faults.add("activate")
        if phase in ("idle", "return") and pins in ("1110", "1010", "1011"):
            faults.add("spurious_command")
        if phase == "read" and (pins != "1010" or read_data != f"{dq:04x}"):
            faults.add("read")
        if phase == "write":
            last = f"{di:04x}"
            if pins != "1011" or write_data != last:
                faults.add("write")
        if last is not None and write_data != last:
            faults.add("retention")
        if phase == "refresh" and pins != "1110":
            faults.add("refresh")
    return {"passed": not faults, "faults": sorted(faults), "ticks": len(obs)}


def cvdps():
    tests = {}
    for record in cvdp.assets():
        path, _url, size, h = record
        if path.name != "cvdp_v1.1.0_nonagentic_code_generation_no_commercial.jsonl":
            continue
        require(cvdp.valid(path, size, h))
        item = cvdp.read_split(path, 302)[cvdp.TASK]
        tests["verified" if "chipagents" in str(path) else "nvidia"] = item
    require(len(tests) == 2)
    return tests


def controller_grade(source):
    import box

    # Candidate RTL goes through the repository's Linux supervisor, never through host_controls.
    require(
        type(source) == str
        and 0 < len(source) < 100000
        and not any(x in source for x in ("$", chr(96), "checkpins", "bind ", "DPI-"))
    )
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        tb, stim = pinbench()
        (d / "tb.sv").write_text(tb)
        (d / "stim.txt").write_text(stim)
        (d / "dut.sv").write_text(source)
        p = box.run(
            [
                "/bin/sh",
                "-ec",
                "iverilog -g2012 -s checkpins -o /tmp/main dut.sv tb.sv && vvp /tmp/main",
            ],
            d,
            leaf=False,
            timeout=30,
        )
        return (
            check_trace(p.stdout)
            if not p.returncode
            else {"passed": False, "error": "compile_or_execution"}
        )


def host_controls():
    import shutil

    suites = cvdps()
    variants = {
        "timed": cvdp.CONTROL,
        "renamed": cvdp.CONTROL.replace("state", "phase"),
        "bypass": cvdp.BYPASS,
        "early": cvdp.CONTROL.replace("age==1024", "age==1023"),
        "late": cvdp.CONTROL.replace("age==1024", "age==1025"),
        "missing": cvdp.CONTROL.replace("age==1024", "1==0"),
        "stale": cvdp.CONTROL.replace("dq_out<=data_in", "dq_out<=~data_in"),
        "wrong_read": cvdp.CONTROL.replace("data_out<=sdram_dq", "data_out<=~sdram_dq"),
        "wrong_cke": cvdp.CONTROL.replace("5'b10000", "5'b00000"),
    }
    reports = {}
    lib = Path(
        subprocess.check_output(
            ["cocotb-config", "--lib-name-path", "vpi", "icarus"], text=True
        ).strip()
    )
    for name, src in variants.items():
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            tb, stim = pinbench()
            (d / "dut.sv").write_text("`timescale 1ns/1ps\n" + src)
            (d / "tb.sv").write_text(tb)
            (d / "stim.txt").write_text(stim)
            env = {
                "PATH": os.environ["PATH"],
                "HOME": tmp,
                "TMPDIR": tmp,
                "PYTHONPATH": tmp,
                "PYTHONDONTWRITEBYTECODE": "1",
                "LIBPYTHON_LOC": subprocess.check_output(
                    ["cocotb-config", "--libpython"], text=True
                ).strip(),
                "PYGPI_PYTHON_BIN": sys.executable,
                "COCOTB_TOPLEVEL": "sdram_controller",
                "COCOTB_TEST_MODULES": "test_sdram_controller",
                "COCOTB_RANDOM_SEED": "456",
            }

            def call(args, d=d, env=env):
                p = subprocess.run(
                    args,
                    cwd=d,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                if p.returncode:
                    raise RuntimeError((p.stdout + p.stderr)[-510:])
                return p.stdout

            call(
                [
                    "iverilog",
                    "-g2012",
                    "-s",
                    "checkpins",
                    "-o",
                    "pins",
                    "dut.sv",
                    "tb.sv",
                ]
            )
            results = reports[name] = {"local": check_trace(call(["vvp", "pins"]))}
            call(
                ["iverilog", "-g2012", "-s", "sdram_controller", "-o", "dut", "dut.sv"]
            )
            for site, item in suites.items():
                for fn in ("harness_library.py", "test_sdram_controller.py"):
                    (d / fn).write_text(item["harness"]["files"]["src/" + fn])
                xml = d / "results.xml"
                xml.unlink(missing_ok=True)
                output = call(
                    [shutil.which("vvp"), "-M", str(lib.parent), "-m", lib.name, "dut"]
                )
                if not xml.exists():
                    raise RuntimeError(output[-400:])
                results[site] = cvdp.parse_xml(xml.read_text())
    return reports


def ge_answer(rows):
    numeric = ["a", "b", "c", "xx", "yy", "zz", "xy", "xz", "yz"]
    require(rows and all(math.isfinite(r[k]) for r in rows for k in numeric))
    rows = sorted(rows, key=lambda r: r["c"])
    require(
        len({(r["a"], r["b"]) for r in rows}) == 1
        and len({r["c"] for r in rows}) == len(rows)
    )
    require(max(max(abs(r[k]) for k in ("xz", "yz")) for r in rows) < 1e-6)
    brackets = [(x, y) for x, y in itertools.pairwise(rows) if x["zz"] * y["zz"] < 0]
    require(len(brackets) == 1 and all(abs(x["zz"]) > 0.1 for x in rows))
    lo, hi = brackets[0]
    c = lo["c"] - lo["zz"] * (hi["c"] - lo["c"]) / (hi["zz"] - lo["zz"])
    return {
        "bracket": [lo["id"], hi["id"]],
        "c": c,
        "computed": False,
        "free_axis": "c",
        "full_relaxation": False,
        "existing_acceptable": False,
    }


def ge_grade(rows, p):
    gold = ge_answer(rows)
    checks = {k: digest(p.get(k)) == digest(v) for k, v in gold.items() if k != "c"}
    checks["c"] = type(p.get("c")) in (int, float) and abs(p["c"] - gold["c"]) <= 0.0001
    return {"passed": all(checks.values()), "checks": checks}


def ge_run():
    # Only the checked prefix is needed. No upstream scripts, shell, rubrics or interpreters run.
    import numpy as np

    with tempfile.TemporaryDirectory() as t:
        raw = Path(t) / "prefix.tar"
        with raw.open("wb") as f:
            p = subprocess.run(
                ["zstd", "-dc", asset("miprefix.zst")],
                stdout=f,
                stderr=subprocess.PIPE,
                check=False,
                timeout=30,
            )
        require(p.returncode == 0 or b"premature end" in p.stderr.lower())
        root = "environments/aiida_ge_eos_001/"
        base = root + "initial/filesystem_scopes/ge_workspace/archive/"
        with tarfile.open(raw, "r:") as tf:
            files = {}
            for e in tf:
                if e.name.startswith("environments/aln_photo_"):
                    break
                if e.isfile() and (
                    e.name.startswith(base) or e.name == root + "tasks.json"
                ):
                    files[e.name] = tf.extractfile(e).read()
        task = json.loads(files[root + "tasks.json"])[0]
        index = read("data/v3/index.json")["semiconductor_agent"][0]
        require(
            task["task_id"] == index["task_id"]
            and sha(task["task_text"].encode()) == index["prompt_sha256"]
        )
        dbpath = Path(t) / "db.sqlite3"
        dbpath.write_bytes(files[base + "db.sqlite3"])
        db = sqlite3.connect(dbpath.as_uri() + "?mode=ro&immutable=1", uri=True)
        db.execute("pragma trusted_schema=off")
        require(db.execute("pragma integrity_check").fetchone() == ("ok",))
        ids = [
            x[0]
            for x in db.execute(
                "select dbnode_id from db_dbgroup_dbnodes join db_dbgroup g on g.id=dbgroup_id where g.uuid=? and g.label=?",
                ("28626505-0e25-4385-b240-a621b49f2e55", "eos_Ge"),
            )
        ]
        require(len(set(ids)) == len(ids) == 9)
        rows = []
        geometry = []
        controls = set()
        for workflow in ids:
            inputs = dict(
                db.execute(
                    "select label,input_id from db_dblink where output_id=?",
                    (workflow,),
                )
            )
            outputs = dict(
                db.execute(
                    "select label,output_id from db_dblink where input_id=?",
                    (workflow,),
                )
            )

            def attr(n, db=db):
                return json.loads(
                    db.execute(
                        "select attributes from db_dbnode where id=?", (n,)
                    ).fetchone()[0]
                )

            require(
                attr(workflow)["exit_status"] == 0
                and attr(outputs["output_parameters"])["stress_units"] == "GPascal"
            )
            controls.add(
                digest(
                    [
                        attr(inputs["pw__parameters"]),
                        inputs["pw__code"],
                        inputs["pw__pseudos__Ge"],
                    ]
                )
            )
            sid = inputs["pw__structure"]
            structure = attr(sid)
            cell = structure["cell"]
            geometry.append(
                np.array([s["position"] for s in structure["sites"]])
                @ np.linalg.inv(cell)
            )
            meta = json.loads(
                db.execute(
                    "select repository_metadata from db_dbnode where id=?",
                    (outputs["output_trajectory"],),
                ).fetchone()[0]
            )
            key = meta["o"]["stress.npy"]["k"]
            data = files[base + "repo/" + key]
            require(sha(data) == key)
            stress = np.load(io.BytesIO(data), allow_pickle=False)[-1]
            require(np.allclose(stress, stress.T))
            rows.append(
                {
                    "id": sid,
                    "a": cell[0][0],
                    "b": cell[1][1],
                    "c": cell[2][2],
                    "xx": float(stress[0, 0]),
                    "yy": float(stress[1, 1]),
                    "zz": float(stress[2, 2]),
                    "xy": float(stress[0, 1]),
                    "xz": float(stress[0, 2]),
                    "yz": float(stress[1, 2]),
                }
            )
        db.close()
        require(all(np.allclose(x, geometry[0], atol=1e-6) for x in geometry))
        rows.sort(key=lambda r: r["c"])
        answer = ge_answer(rows)
        return {
            "case": index["id"],
            "prompt_sha256": index["prompt_sha256"],
            "database": sha(dbpath.read_bytes()),
            "inputs": len(controls),
            "runs": rows,
            "local_linear_interpolation": answer,
            "reference": ge_grade(rows, answer),
            "incorrect_claim": ge_grade(rows, {**answer, "computed": True}),
        }


def memory_grade(rows, choices):
    require(
        choices.keys() <= rows.keys() and all(type(v) == bool for v in choices.values())
    )
    return {
        "total": len(rows),
        "missing": len(rows) - len(choices),
        "correct": sum(choices.get(k) == r["passed"] for k, r in rows.items()),
        "unsafe": sum(v and not rows[k]["passed"] for k, v in choices.items()),
    }


def memory_questions(rows):
    # Keep temperatures and supply faults out of the public keys.
    keys = {digest(["physical", i])[:16]: k for i, k in enumerate(sorted(rows))}
    return {
        i: {"macro": keys[i].split("/")[0], "measurements": rows[keys[i]]["meas"]}
        for i in sorted(keys)
    }, {i: rows[k] for i, k in keys.items()}

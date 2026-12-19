"""Limited, explicit upstream replays. Never interpret controls as candidate model scores."""

import csv, io, itertools, json, math, os, re, subprocess, sys, tempfile
from pathlib import Path
from v6.seal import sha, require

V = Path("vault/v9")

# For each predicate, a separate executable specification on a small two-state domain.
REF = {
    15: ("fifo_empty rd_pop", lambda a, b: not (a and b)),
    16: ("fifo_full wr_push", lambda a, b: not (a and b)),
    17: ("rd_pop fifo_out_data rd_data", lambda a, b, c: not a or b == c),
    67: (
        "fifo_empty rd_pop wr_push wr_data rd_data",
        lambda a, b, c, d, e: not (a and b) or (c and d == e),
    ),
    68: ("fifo_full wr_push rd_pop", lambda a, b, c: not (a and b) or c),
    69: (
        "fifo_empty rd_pop wr_push fifo_out_data rd_data wr_data",
        lambda a, b, c, d, e, f: not b or (d == e if not a else (not c or f == e)),
    ),
    72: ("re ra entries", lambda a, b, c: not a or b < c),
    73: ("we wa entries", lambda a, b, c: not a or b < c),
    74: ("we re wa ra", lambda a, b, c, d: not (a and b) or c != d),
    75: (
        "addr_aw_seen we wa symbolic_constant_a",
        lambda a, b, c, d: not (a and b) or c != d,
    ),
    76: (
        "addr_ar_seen re ra symbolic_constant_a",
        lambda a, b, c, d: not (a and b) or c != d,
    ),
    77: (
        "addr_first_aw_seen re ra symbolic_constant_a",
        lambda a, b, c, d: a or not b or c != d,
    ),
    78: ("latency_cnt wr_latency", lambda a, b: a <= b),
}
QUARANTINE = {67, 68, 69}


def vector_names(names):
    values = "ra wa symbolic_constant_a latency_cnt wr_latency wr_data rd_data fifo_out_data".split()
    return itertools.product(
        *(
            range(1, 5) if n == "entries" else range(4) if n in values else range(2)
            for n in names
        )
    )


def vectors(idx, ref):
    names, oracle = REF[idx]
    names = names.split()
    body = ref.split("(tb_reset)", 1)[1].strip()[:-2].strip()
    if "|->" in body:
        left, right = body[1:-1].split("|->")
        body = f"!({left}) || ({right})"
    require(re.fullmatch("[a-zA-Z0-9_!|&'=<> ()]+", body))
    program = ["module top; integer " + ",".join(names) + "; initial begin"]
    expected = []
    for point in vector_names(names):
        program.append("".join(f"{name}={value};" for name, value in zip(names, point)))
        program.append(f'$display("%b",({body}));')
        expected.append(int(oracle(*point)))
    program.append("end endmodule")
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "test.v").write_text("\n".join(program))
        subprocess.run(
            ["iverilog", "-g2012", "-o", "test.vvp", "test.v"],
            check=True,
            cwd=tmp,
            timeout=15,
        )
        raw = subprocess.check_output(
            ["vvp", "test.vvp"], cwd=tmp, timeout=15, text=True
        )
    actual = [int(x) for x in raw.splitlines()]
    require(len(actual) == len(expected) and set(actual) <= {0, 1})
    return expected, actual


def fv():
    data = (V / "FVEval/data_nl2sva/data/nl2sva_human.csv").read_bytes()
    require(
        sha(data) == "4d05a56b3ff233d4cf811a630aa6f4901a7881f7cf86cec21e21c855454be846"
    )
    rows = list(csv.DictReader(io.StringIO(data.decode())))
    results = {}
    for idx in REF:
        row = rows[idx]
        expected, actual = vectors(idx, row["ref_solution"])
        diff = sum(x != y for x, y in zip(expected, actual))
        if idx not in QUARANTINE:
            require(diff == 0 and set(actual) == {0, 1})
        results[str(idx)] = dict(
            task=row["design_name"] + "/" + row["task_id"],
            vectors=len(actual),
            false=actual.count(0),
            mismatch=diff,
            quarantined=idx in QUARANTINE,
            digest=sha(bytes(actual)),
        )
    return results


def spec():
    base = V / "DRAMSpec"
    u = subprocess.run(
        ["./build/debug/dramspec_test"],
        cwd=base,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=40,
    )
    require("Running 33 test cases" in u.stdout and "No errors detected" in u.stdout)
    pairs = [
        ("techddr3_5x", "parddr3"),
        ("tech_28nm_ddr4_8G_1024x16", "par_ddr4_8G_512x16"),
    ]
    for chip in (
        "hynix_2012_1.2V_dummyless",
        "hynix_2014_1.2V_8Gb_HBM",
        "hynix_H5AN4G8NAFR_8x512Mb_x8",
        "samsung_2014_1.0V_8Gb",
    ):
        pairs.append(("tech_" + chip, "arch_" + chip))
    cases = {}
    for tech, arch in pairs:
        output = subprocess.check_output(
            [
                "./dramspec",
                "-t",
                "technology_input/" + tech + ".json",
                "-p",
                "architecture_input/" + arch + ".json",
                "-term",
            ],
            cwd=base,
            text=True,
            timeout=10,
        )

        def read(key, unit):
            (v,) = re.findall(
                r"^" + key + r"\s+\[" + unit + r"\]\s+([0-9.]+)", output, re.M
            )
            return float(v)

        mhz = read("DRAM frequency", "MHz")
        points = {}
        for k in ("tRCD", "tRAS", "tRP", "tRC", "tRFC"):
            ns = read(k, "ns")
            native = read(k, "cc")
            cycles = ns * mhz / 1000
            points[k] = dict(
                ns=ns, upstream=native, ceil=math.ceil(cycles), floor=math.floor(cycles)
            )
        cases[arch] = dict(tech=tech, mhz=mhz, points=points)
    return dict(unit_pass=33, cases=cases)


def sram():
    cwd = (V / "oram").resolve()
    env = dict(
        os.environ,
        OPENRAM_HOME=str(cwd / "compiler"),
        OPENRAM_TECH=str(cwd / "technology"),
        PYTHONPATH=os.pathsep.join([str(cwd.parent), str(cwd / "compiler/tests")]),
    )
    tests = {}
    for name in (
        "00_read_config",
        "05_bitcell_array",
        "06_hierarchical_decoder_16row",
        "19_single_bank_2mux",
        "19_single_bank_4mux",
    ):
        path = "compiler/tests/" + name + "_test.py"
        cmd = [sys.executable, "-B"]
        if name.startswith("00"):
            cmd.append(path)
        else:
            cmd += [
                "-c",
                f'import openram,runpy;openram.OPTS.netlist_only=True;runpy.run_path("{path}",run_name="__main__")',
                "-n",
                "-t",
                "freepdk45",
            ]
        out = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            timeout=90,
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        require("\nOK\n" in out.stdout)
        tests[name] = int(re.search(r"Ran (\d+) test", out.stdout).group(1))
    return dict(test_pass=tests, netlist_only=True, physical_signoff=None)


def wafer_demo():
    from PIL import Image

    base = V / "wam"
    (f,) = (base / "finetune_data").glob("*.json")
    classes = [
        "no specific",
        "center",
        "donut",
        "edge_loc",
        "edge_ring",
        "loc defect",
        "near_full",
        "scratch",
        "random",
    ]
    rows = json.loads(f.read_text())
    require(len(rows) == len(classes))

    def signature(img):
        return sorted(sha(img.rotate(k * 90).tobytes()) for k in range(4))[0]

    refs = {}
    cases = []
    for i, row in enumerate(rows):
        require(
            classes[i] in row["messages"][1]["content"].lower()
            and len(row["messages"]) == 4
        )
        with Image.open(base / row["images"][0]) as img:
            rgb = img.convert("RGB")
        refs[signature(rgb)] = i
        cases.append(rgb)
    require(len(refs) == len(classes))
    # Positive control explicitly has access to the nine source images.
    observed = [refs[signature(img.rotate(j * 90))] for img in cases for j in range(4)]
    labels = [i for i in range(len(classes)) for j in range(4)]
    return dict(
        images=len(rows),
        turn_pairs=sum(len(x["messages"]) // 2 for x in rows),
        rotated_cases=len(labels),
        lookup_correct=sum(a == b for a, b in zip(labels, observed)),
        constant_correct=labels.count(0),
        generalization=None,
    )


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    options = {"spec": spec, "fv": fv, "sram": sram, "wafer_demo": wafer_demo}
    p.add_argument("kind", choices=options)
    print(json.dumps(options[p.parse_args().kind](), sort_keys=True, indent=2))

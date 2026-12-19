"""B060. Unmodified timed simulation, one separately labelled adaptation and a directed USB probe."""

import collections
import re
import shutil
import subprocess
from pathlib import Path

from v11.core import digest, encode, read, require
from v17.eda import RESULT
from v17.eda_source import crg_cases

DATA = Path("data/v18").resolve()
SEEDS = (101, 211)
READY = {"spi", "pcm_slv", "usb_phy", "wb_conmax", "wb_dma"}
IDLE = {"pcm_slv", "wb_conmax"}


def run(root, args, *, fail=True):
    return subprocess.run(
        args, cwd=root, text=True, capture_output=True, check=fail, timeout=160
    )


def simulate_usb(root, files):
    run(
        root,
        [
            "iverilog",
            "-g2012",
            "-s",
            "observe",
            "-I",
            files[0].parent,
            "-o",
            "wave",
            *files,
            DATA / "eda_usb.sv",
        ],
    )
    log = run(root, ["vvp", "wave"]).stdout
    traces = re.findall(r"^OBS +(\d+) ([01xz]+)$", log, re.MULTILINE)
    require([int(i) for i, _ in traces] == [i // 2 for i in range(224)])
    return [s for _, s in traces]


def measure_usb(root, files, sdcs):
    rtl = files[0].parent
    script = "read_verilog *.v; hierarchy -top usb_phy; proc; check -assert"
    observed = run(rtl, ["yosys", "-q", "-p", script], fail=False)
    require(
        observed.returncode != 0
        and "multiple conflicting drivers for usb_phy." in observed.stderr
        and "Found 1 problems" in observed.stderr
    )
    drivers = sorted(re.findall(r"port (\w+)\[0\] of cell (\w+)", observed.stderr))
    top = rtl / "usb_phy_top.v"
    original = top.read_text()
    isolated = {}
    for name, driver in [("crg_only", "i_rx_phy"), ("rx_only", "i_usb_crg")]:
        start = original.index(driver)
        end = original.index(");", start)
        fragment = original[start:end]
        rewritten, count = re.subn(r"\(\s*fs_ce\s*\)", "()", fragment)
        require(count == 1)
        modified = root / (name + ".v")
        modified.write_text(original[:start] + rewritten + original[end:])
        traces = simulate_usb(
            root, [modified if path == top else path for path in files]
        )
        isolated[name] = "".join(row[-1] for row in traces)
    assumptions = []
    for path in sdcs:
        lines = [
            s.strip()
            for s in path.read_text().splitlines()
            if s.startswith("create_generated_clock")
        ]
        require(len(lines) == 1)
        line = lines[0]
        require(
            "-source [get_ports clk]" in line and "[get_pins i_usb_crg/clk_o]" in line
        )
        m = re.search(r"-divide_by (\d+)", line)
        assumptions.append(int(m[1]) if m else None)
    return {
        "samples": simulate_usb(root, files),
        "isolated": isolated,
        "drivers": [list(d) for d in drivers],
        "explicit_divisor": assumptions,
    }


def usb_expected():
    out = []
    for n in range(112):
        cycle = n % 56
        reset_n = int(cycle >= 4)
        released = int(cycle >= 20)
        strobe = int(cycle >= 24 and cycle % 4 == 0)
        for clk in (1, 0):
            out.append(f"{reset_n}{clk}{clk}{released}{strobe}")
    return out


def usb_check(samples, divisor, target):
    # Only the scoped source, sink and explicit /N relationship are checked here.
    if type(divisor) is not int or divisor < 1 or target != "i_usb_crg/clk_o":
        return False
    if not samples or any(len(s) != 5 or set(s) - set("01") for s in samples):
        return False
    edges = [
        k
        for k, s in enumerate(samples)
        if s[2] == "1" and (not k or samples[k - 1][2] == "0")
    ]
    return edges == list(range(0, len(samples), 2 * divisor)) and all(
        s[1] == s[2] for s in samples
    )


def observe(root, tb, key):
    text = tb.read_text()
    failures = {}
    for seed in SEEDS:
        p = run(
            root,
            [
                root / key / "Vstudy",
                f"+verilator+seed+{seed}",
                "+verilator+error+limit+100000",
            ],
        )
        raw = p.stdout + p.stderr
        finish = re.findall(r"^STOP 2048 (\d+) 0 0$", raw, re.MULTILINE)
        require(len(finish) == 1)
        matches = re.findall(r"%Error: (\w+\.s?v):(\d+): Assertion failed", raw)
        require(len(matches) == raw.count("%Error"))
        events = collections.Counter()
        for filename, number in matches:
            if filename == tb.name:
                start = "\n".join(text.splitlines()[: int(number)])
                kind = re.findall(r"\b(assume|assert)\b", re.sub(r"//.*", "", start))[
                    -1
                ]
            else:
                require(filename.endswith(".v"))
                kind = "rtl"
            events[f"{kind}:{filename}:{number}"] += 1
        failures[str(seed)] = {
            "slots": 2048,
            "ticks": int(finish[0]),
            "failures": dict(events),
        }
    return failures


def build(root, case, files, tb):
    top = re.search(r"^\s*module\s+(\w+)", tb.read_text(), re.MULTILINE)[1]
    args = [
        shutil.which("verilator_bin") or "verilator",
        "--assert",
        "--timing",
        "--top-module",
        top,
        "-Wno-fatal",
        "+1364-2005ext+v",
        "-I" + str(files[0].parent),
        *files,
        tb,
    ]
    lint = run(root, [*args, "--lint-only"], fail=False)
    if lint.returncode:
        # Keep only audited basenames and line numbers. No source text or local paths.
        loc = re.findall(
            r"^%Error(?:-\w+)?: .*?/(\w+\.s?v):(\d+):", lint.stderr, re.MULTILINE
        )
        require(loc)
        return {"failed_at": [loc[0][0], int(loc[0][1])]}
    run(
        root,
        [
            *args,
            "--cc",
            "--exe",
            "--build",
            "--prefix",
            "Vstudy",
            "-j",
            "4",
            "--Mdir",
            case,
            DATA / "eda_driver.cpp",
        ],
    )
    return {"bounded": observe(root, tb, case)}


def measure(root):
    rows = {}
    base = read(RESULT)["iwls"]
    bench = next(root.glob("LLM4DC-*/bench_crg/iwls_crg_m"))
    for case, files, _, tb, sdcs, spec in crg_cases(bench):
        require(
            base[case]["fingerprints"]
            == {f.name: digest(f) for f in [spec, tb, *files, *sdcs]}
        )
        rows[case] = build(root, case, files, tb)
        if case == "usb_phy":
            usb = measure_usb(root, files, sdcs)
        if case == "mc":
            original = tb.read_text()
            source = "##0 $stable(wb_stb_i) throughout !wb_cyc_i"
            require(original.count(source) == 1)
            local = root / "mc_local.sv"
            local.write_text(
                original.replace(source, "($stable(wb_stb_i) && !wb_cyc_i)")
            )
            adapted = build(root, "mc_local", files, local)
    return {"tb": rows, "usb": usb, "mc_local": adapted}


def verify(bundle):
    require(set(bundle) == {"tb", "mc_local", "usb"})
    rows = bundle["tb"]
    reference = read(RESULT)["iwls"]
    require(len(rows) == 22 and rows.keys() == reference.keys())
    for k, row in (rows | {"mc_local": bundle["mc_local"]}).items():
        if k not in READY | {"mc_local"}:
            require(set(row) == {"failed_at"})
            f, n = row["failed_at"]
            require(f in reference[k]["fingerprints"] and type(n) is int and n > 0)
            continue
        require(set(row) == {"bounded"} and set(row["bounded"]) == set(map(str, SEEDS)))
        for run in row["bounded"].values():
            require(
                set(run) == {"slots", "ticks", "failures"}
                and run["slots"] == 2048
                and type(run["ticks"]) is int
                and run["ticks"] > 0
            )
            fail = run["failures"]
            require(type(fail) is dict and bool(fail) == (k not in IDLE))
            for location, n in fail.items():
                role, file, line = location.split(":")
                expected = k + "_generated_tb.sv" if k != "mc_local" else "mc_local.sv"
                require(
                    (file == expected and role in ("assume", "assert"))
                    or (
                        role == "rtl"
                        and file
                        in reference.get("mc" if k == "mc_local" else k, {}).get(
                            "fingerprints", {}
                        )
                        and file.endswith(".v")
                    )
                )
                require(
                    line.isdecimal()
                    and int(line) > 0
                    and type(n) is int
                    and 0 < n < 100000
                )
            if fail:
                require({t.split(":")[0] for t in fail} >= {"assume", "assert"})
    usb = bundle["usb"]
    require(
        set(usb) == {"samples", "explicit_divisor", "isolated", "drivers"}
        and encode(usb["explicit_divisor"]) == encode([None, 1])
    )
    samples = usb["samples"]
    wave = [s[:5] for s in samples]
    require(wave == usb_expected())
    conflicts = 0
    for i, s in enumerate(samples):
        require(
            len(s) == 7 and s[5] in "01x" and s[6] == (s[4] if s[4] == s[5] else "x")
        )
        if i % 2 == 0 and s[3] == "1":
            require(s[5] != "x")
            conflicts += int(s[4] != s[5])
    require(conflicts == 40)
    require(usb["drivers"] == [["fs_ce", "i_rx_phy"], ["fs_ce_o", "i_usb_crg"]])
    require(
        usb["isolated"]
        == {
            key: "".join(s[index] for s in samples)
            for key, index in [("crg_only", 4), ("rx_only", 5)]
        }
    )
    pin = "i_usb_crg/clk_o"
    require(
        [
            usb_check(wave, n, t)
            for n, t in [(None, pin), (1, pin), (4, pin), (1, "i_usb_crg/fs_ce_o")]
        ]
        == [False, True, False, False]
    )
    return {
        "original": len(rows),
        "bounded": len(READY),
        "diagnostics": len(READY - IDLE),
        "unexercised": len(IDLE),
        "mc_adapted": 1,
        "usb_samples": len(wave),
        "usb_master_ratio": 1,
        "post_reset_bus_conflicts": conflicts,
        "usb_enable_rises": sum(s[4] == "1" for s in wave[::2]),
        "formal_pass": None,
    }

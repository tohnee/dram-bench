"""Pinned external evidence only. No model scoring or official leaderboard parity."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "data/v5/cvdp-lock.json"
BASE = ROOT / "vault/v5/cvdp"
NV = BASE / "nvidia/cvdp-benchmark-dataset"
CA = BASE / "chipagents"
TASK = "cvdp_copilot_sdram_controller_0001"
SPLITS = {
    "nonagentic_code_generation_no_commercial": 302,
    "agentic_code_generation_no_commercial": 92,
    "nonagentic_code_comprehension": 123,
    "agentic_heavy_code_generation_no_commercial": 75,
    "nonagentic_code_generation_commercial": 187,
    "agentic_code_generation_commercial": 68,
    "agentic_heavy_code_generation_commercial": 25,
}
NON, AGENT, QA, HEAVY, *COMMERCIAL = SPLITS


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def assets():
    lock = json.loads(LOCK.read_text())
    require(lock["format"] == "cvdp-1", "unsupported lock schema")
    entries = dict(lock["artifacts"])
    for src in lock["sources"]:
        dataset = src["dataset"]
        rev = src["revision"]
        require(re.fullmatch("[0-9a-f]{40}", rev), "unversioned source")
        for rel, (size, digest) in src["files"].items():
            url = (
                f"https://huggingface.co/datasets/{dataset}/resolve/{rev}/"
                + urllib.parse.quote(rel)
            )
            name = dataset + "/" + rel
            require(name not in entries, "duplicate lock path")
            entries[name] = (url, size, digest)
    for rel, (url, size, digest) in entries.items():
        path = BASE / rel
        require(
            path.resolve().is_relative_to(BASE.resolve()) and not path.is_symlink(),
            "unsafe path",
        )
        require(re.fullmatch("[0-9a-f]{64}", digest) and size >= 0, "missing digest")
        yield path, url, size, digest


def valid(path, size, digest):
    return path.is_file() and path.stat().st_size == size and sha(path) == digest


def fetch_one(item):
    path, url, size, digest = item
    if valid(path, size, digest):
        return
    require(
        not path.exists(),
        f"Existing file fails lock, inspect locally before retry: {path}",
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        subprocess.run(
            [
                "curl",
                "-q",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--retry",
                "3",
                "--connect-timeout",
                "30",
                "--max-time",
                "1800",
                "-fsSL",
                url,
                "-o",
                str(tmp),
            ],
            check=True,
        )
        require(valid(tmp, size, digest), f"corrupt download: {path}")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def verify(items):
    bad = [str(p) for p, url, size, digest in items if not valid(p, size, digest)]
    require(not bad, f"{len(bad)} missing or corrupt: {bad[:3]}")
    return {
        "files": len(items),
        "bytes": sum(item[2] for item in items),
        "lock_sha256": sha(LOCK),
    }


def read_split(path, expected):
    records = {}
    with path.open() as f:
        for line in f:
            row = json.loads(line)
            key = row["id"]
            require(
                isinstance(key, str) and key and key not in records,
                f"invalid or duplicate ID: {key}",
            )
            require(
                row["categories"]
                and (row.get("prompt") or row.get("input", {}).get("prompt")),
                f"missing category or prompt: {key}",
            )
            records[key] = row
    require(len(records) == expected, f"count mismatch: {path.name}")
    return records


def changes(original, revised):
    require(original.keys() == revised.keys(), "unpaired IDs")

    def prompt(x):
        return x["input"]["prompt"] if "input" in x else x["prompt"]

    def context(x):
        return x.get("input", x).get("context")

    pairs = [(x, revised[k]) for k, x in original.items()]
    return {
        "matched_ids": len(pairs),
        "changed_record": sum(a != b for a, b in pairs),
        "changed_prompt": sum(prompt(a) != prompt(b) for a, b in pairs),
        "changed_context": sum(context(a) != context(b) for a, b in pairs),
        "changed_harness": sum(a["harness"] != b["harness"] for a, b in pairs),
    }


def contexts(rows):
    folder = NV / "cvdp_v1.1.0_agentic_heavy_code_generation_public"
    manifest = (folder / "manifest.txt").read_text()
    refs = re.findall(
        r"id: (\S+)\s+original_commit: [a-f0-9]{40}\s+sanitized_commit: ([a-f0-9]{40})\s+ref: (\S+)",
        manifest,
    )
    require(
        len(refs) == len(rows) and {k for k, _, _ in refs} == rows.keys(),
        "context manifest mismatch",
    )
    wanted = {}
    for k, commit, ref in refs:
        ctx = rows[k]["context"]
        require(
            ctx["commit"] == commit and re.fullmatch("[A-Za-z0-9_.-]+", ctx["repo"]),
            "wrong context",
        )
        wanted.setdefault(ctx["repo"], set()).add((commit, ref))
    require(len(wanted) == 40, "missing Git bundle")
    for repo, values in wanted.items():
        path = folder / (repo + ".bundle")
        output = subprocess.check_output(
            ["git", "bundle", "list-heads", str(path)], text=True
        )
        require(
            {tuple(s.split()) for s in output.splitlines()} == values,
            "unmatched bundle refs",
        )
    return {"repositories": len(wanted), "matched_context_refs": len(refs)}


def audit():
    splits = {}
    details = {}
    comparison = {}
    for name, n in SPLITS.items():
        f = NV / f"cvdp_v1.1.0_{name}.jsonl"
        records = read_split(f, n)
        splits[name] = records
        details[name] = {
            "rows": len(records),
            "nonempty_response_rows": sum(
                bool(x.get("output", {}).get("response")) for x in records.values()
            ),
            "nonempty_output_context_or_patch_rows": sum(
                any(
                    bool(v)
                    for v in x.get(
                        "patch", x.get("output", {}).get("context", {})
                    ).values()
                )
                for x in records.values()
            ),
            "category": dict(Counter(x["categories"][0] for x in records.values())),
        }
        if name.endswith("_no_commercial"):
            (other,) = CA.glob("*/" + f.name)
            comparison[name] = changes(records, read_split(other, n))
    ids = set().union(*splits.values())
    require(len(ids) == sum(SPLITS.values()), "cross-split duplicate IDs")
    folders = CA / "ChipBench-verified"
    triplets = [
        {str(p)[: -len(s)] for p in folders.rglob("*" + s)}
        for s in ["_prompt.txt", "_ref.sv", "_test.sv"]
    ]
    require(
        triplets[0] == triplets[1] == triplets[2] and len(triplets[0]) == 134,
        "ChipBench triples",
    )
    rtllm = CA / "RTLLM-verified"
    designs = {p.parent for p in rtllm.rglob("design_description.txt")}
    require(
        len(designs) == 50
        and all(
            (d / "testbench.v").is_file() and len(list(d.glob("verified_*.v"))) == 1
            for d in designs
        ),
        "RTLLM triples",
    )
    cards = {}
    for readme in sorted(CA.glob("*/README.md")):
        (line,) = re.findall(
            r"^\| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|$",
            readme.read_text(),
            re.MULTILINE,
        )
        require(int(line[0]) == sum(map(int, line[1:])), "invalid card")
        cards[readme.parent.name] = dict(
            zip(["tasks", "agree", "weak_only", "unfair_only", "both"], map(int, line))
        )
        ((added, remaining),) = re.findall(
            r"added checks for unchecked spec behaviour\s+in (\d+) tasks. In (\d+) tasks with weak tests",
            readme.read_text(),
        )
        card = cards[readme.parent.name]
        card.update(added_checks=int(added), unstrengthened=int(remaining))
        require(
            card["weak_only"] + card["both"] == int(added) + int(remaining),
            "weak test accounting",
        )
    require(
        len(cards) == 5 and sum(c["tasks"] for c in cards.values()) == 653,
        "card totals",
    )
    merc = set().union(*(splits[k] for k in [NON, AGENT, QA]))
    verified = set().union(*(splits[k] for k in [NON, AGENT, HEAVY]))
    return {
        "nvidia_unique_ids": len(ids),
        "splits": details,
        "heavy_context": contexts(splits[HEAVY] | splits[COMMERCIAL[-1]]),
        "mercor_candidate_only": {
            "total": len(merc),
            "code": len(merc) - len(splits[QA]),
            "comprehension": len(splits[QA]),
            "commercial_excluded": sum(len(splits[k]) for k in COMMERCIAL),
            "open_heavy_excluded": len(splits[HEAVY]),
        },
        "chipagents_verified": {
            "total": len(verified) + len(triplets[0]) + len(designs),
            "cvdp": len(verified),
            "chipbench": len(triplets[0]),
            "chipbench_unique_file_sha256_counts": {
                suffix: len({sha(p) for p in folders.rglob("*" + suffix)})
                for suffix in ["_ref.sv", "_test.sv", "_prompt.txt"]
            },
            "rtllm": len(designs),
            "shared_cvdp_ids_with_mercor_candidate": len(merc & verified),
            "comparison": comparison,
        },
        "upstream_classification_not_independently_reproduced": cards,
        "upstream_card_totals": dict(
            sum((Counter(v) for v in cards.values()), Counter())
        ),
        "id_token_screen_only": {
            k: sorted(
                i
                for i in v
                if re.search(
                    r"(?:^|_)(?:[slp]*ddr[0-9]*|s?dram|jedec)(?:_|$)", i, re.IGNORECASE
                )
            )
            for k, v in splits.items()
        },
    }


# New controls for the simplified, active-high pin vocabulary of this exercise.
# They must never be used as a JEDEC pin model or as candidate solutions.
PORTS = """module sdram_controller(
 input clk,reset,read,write, input [23:0] addr, input [15:0] data_in, sdram_dq,
 output logic [15:0] data_out,dq_out, output sdram_clk,
 output logic sdram_cke,sdram_cs,sdram_ras,sdram_cas,sdram_we,
 output [12:0] sdram_addr, output [1:0] sdram_ba);
 assign sdram_clk=clk;
 assign sdram_addr=addr[12:0];
 assign sdram_ba=addr[14:13];
"""
BYPASS = (
    PORTS
    + """
 wire state = read | write;
 always @(posedge clk) {sdram_cke,sdram_cs,sdram_ras,sdram_cas,sdram_we}<=5'b11110;
 assign data_out=sdram_dq;
 assign dq_out=data_in;
endmodule
"""
)
CONTROL = (
    PORTS
    + """
 integer age;
 reg [1:0] state;
 reg wr;
 always @(posedge clk or posedge reset) begin
   {sdram_cke,sdram_cs,sdram_ras,sdram_cas,sdram_we}<=5'b10000;
   if(reset) begin
     age<=0; state<=0; wr<=0; dq_out<=0; data_out<=0;
   end else case(state)
     0: if(age==9) begin state<=1; age<=0; end else age<=age+1;
     1: if(read || write) begin
          wr<=write; state<=2; age<=0;
          {sdram_cs,sdram_ras,sdram_cas}<=3'b111;
        end else if(age==1024) begin
          {sdram_cs,sdram_ras,sdram_cas}<=3'b111;
          age<=0;
        end else age<=age+1;
     2: begin
          {sdram_cs,sdram_cas,sdram_we} <= {2'b11,wr};
          if(wr) dq_out<=data_in; else data_out<=sdram_dq;
          state<=3;
        end
     3: begin state<=1; age<=0; end
   endcase
 end
endmodule
"""
)
# Separate black-box check. Never inject into an upstream test or merge its score.
GUARD = """import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

@cocotb.test()
async def command_sequence(dut):
    for key in ['read','write','addr','data_in','sdram_dq']:
        getattr(dut,key).value=0
    dut.reset.value=1
    cocotb.start_soon(Clock(dut.clk,10,unit='ns').start())
    async def tick():
        await FallingEdge(dut.clk)
        assert dut.sdram_cke.value==1, "CKE"
    def pins():
        return tuple(int(getattr(dut,'sdram_'+k).value) for k in ('cs','ras','cas','we'))
    await tick()
    dut.reset.value=0
    for _ in range(10): await tick()
    for mode,data in [('read',0x39A4),('write',0xA91D)]:
        getattr(dut,mode).value=1
        dut.data_in.value=data
        dut.sdram_dq.value=data
        await tick()
        assert pins()[:3]==(1,1,1), "ACT"
        await tick()
        assert pins()==(1,0,1,int(mode=='write')), "RW"
        result=dut.data_out if mode=='read' else dut.dq_out
        assert result.value==data, "DATA"
        getattr(dut,mode).value=0
        await tick()
        assert pins()!=(1,1,1,0), "RETURN_IDLE"
    for _ in range(1024):
        await tick()
        assert pins()!=(1,1,1,0), "EARLY_REFRESH"
    await tick()
    assert pins()==(1,1,1,0), "MISSING_REFRESH"
"""


def parse_xml(text):
    root = ET.fromstring(text)
    cases = list(root.iter("testcase"))
    require(
        root.tag == "testsuites"
        and cases
        and not list(root.iter("skipped"))
        and not list(root.iter("error")),
        "no valid completed test",
    )
    failures = list(root.iter("failure"))
    if failures:
        return {
            "tests": len(cases),
            "status": "rejected"
            if all(x.get("error_type") == "AssertionError" for x in failures)
            else "error",
            "types": [x.get("error_type") for x in failures],
            "reasons": [
                x.get("error_msg", "").partition("\n")[0][:100] for x in failures
            ],
        }
    return {"tests": len(cases), "status": "passed"}


def simulate(deps, sv, files, top="sdram_controller", module="test_sdram_controller"):
    sys.path.insert(0, str(ROOT / "tools"))
    from box import run

    with tempfile.TemporaryDirectory() as tmp:
        for name, content in files.items():
            require(re.fullmatch(r"[a-z0-9_]+\.py", name), "unexpected file")
            (Path(tmp) / name).write_text(content)
        (Path(tmp) / "top.sv").write_text("`timescale 1ns/1ps\n" + sv)
        cmd = """set -eu
export PYTHONPATH=/coco:/work
export LIBPYTHON_LOC=/usr/lib/x86_64-linux-gnu/libpython3.13.so.1.0 PYGPI_PYTHON_BIN=/usr/bin/python3
export COCOTB_RANDOM_SEED=214 COCOTB_TEST_MODULES="$2" COCOTB_TOPLEVEL="$1" TOPLEVEL_LANG=verilog COCOTB_RESULTS_FILE=/tmp/results.xml
iverilog -B/eda/lib/x86_64-linux-gnu/ivl -g2012 -s "$1" -o /tmp/top.vvp /work/top.sv
cd /tmp
vvp -M/eda/lib/x86_64-linux-gnu/ivl -M/coco/cocotb/libs -m libcocotbvpi_icarus /tmp/top.vvp >&2
cat /tmp/results.xml"""
        proc = run(
            ["/bin/bash", "-c", cmd, "control", top, module],
            tmp,
            leaf=False,
            mounts=[(deps, "/coco")],
        )
        require(proc.returncode == 0, proc.stderr[-800:])
        return parse_xml(proc.stdout)


def verified_controls():
    from box import run

    rt = CA / "RTLLM-verified/Memory/FIFO/asyn_fifo"
    cb = CA / "ChipBench-verified/Verilog Gen/dataset_self_contain"
    root = "Prob030_simple_implementation_RAM"
    ref = (cb / (root + "_ref.sv")).read_text()
    ram = ref.replace("module RefModule", "module TopModule")
    fifo = (
        (rt / "verified_asyn_fifo.v")
        .read_text()
        .replace("module verified_asyn_fifo", "module asyn_fifo")
    )
    cases = {
        "rtllm_async_fifo": (
            "asyn_fifo_tb",
            {
                "test.sv": (rt / "testbench.v").read_text(),
                **{
                    n: (rt / n).read_text()
                    for n in ("wfull.txt", "rempty.txt", "tdata.txt")
                },
            },
            {
                "reference": fifo,
                "inverted_empty": fifo.replace(
                    "assign rempty = (", "assign rempty = !("
                ),
            },
        ),
        "chipbench_ram": (
            "tb",
            {"test.sv": (cb / (root + "_test.sv")).read_text(), "ref.sv": ref},
            {
                "reference": ram,
                "read_zero": ram.replace("read_en? myRAM[read_addr]", "read_en? 4'd0"),
            },
        ),
    }
    checks = {}
    for name, (top, suite, designs) in cases.items():
        checks[name] = {}
        for mutation, rtl in designs.items():
            with tempfile.TemporaryDirectory() as tmp:
                for file, source in (suite | {"candidate.sv": rtl}).items():
                    (Path(tmp) / file).write_text(source)
                cmd = """set -eu
cp /work/* /tmp/
cd /tmp
iverilog -B/eda/lib/x86_64-linux-gnu/ivl -g2012 -s "$1" -o sim.vvp *.sv
vvp -M/eda/lib/x86_64-linux-gnu/ivl sim.vvp"""
                proc = run(["/bin/bash", "-c", cmd, "verified", top], tmp, leaf=False)
                if top == "tb":
                    if proc.returncode != 0:
                        require(
                            "Unable to bind wire/reg/memory `tb_mismatch'"
                            in proc.stderr,
                            proc.stderr[-500:],
                        )
                        checks[name]["adapter"] = (
                            "remove forward tb_mismatch reference from waveform dump only"
                        )
                        (Path(tmp) / "test.sv").write_text(
                            suite["test.sv"].replace(
                                "stim1.clk, tb_mismatch, clk", "stim1.clk, clk"
                            )
                        )
                        proc = run(
                            ["/bin/bash", "-c", cmd, "verified", top], tmp, leaf=False
                        )
                    else:
                        checks[name]["adapter"] = "none"
                require(
                    proc.returncode == 0 and "TIMEOUT" not in proc.stdout,
                    proc.stderr[-500:],
                )
                out = proc.stdout

                if top == "tb":
                    ((miss, total),) = re.findall(
                        r"Mismatches: (\d+) in (\d+) samples", out
                    )
                    require(
                        int(total) > 0 and 0 <= int(miss) <= int(total),
                        "empty RAM simulation",
                    )
                    checks[name][mutation] = {
                        "passed": int(miss) == 0,
                        "mismatches": int(miss),
                        "samples": int(total),
                    }
                else:
                    require(
                        out.count("Your Design Passed")
                        + out.count("===========Error===========")
                        == 1,
                        "ambiguous FIFO simulation",
                    )
                    checks[name][mutation] = {
                        "passed": "Your Design Passed" in out,
                        "readmem_warnings": out.count("Not enough words"),
                    }
                    checks[name]["adapter"] = (
                        "rename verified_asyn_fifo to asyn_fifo in reference"
                    )
                require(
                    checks[name][mutation]["passed"] == (mutation == "reference"),
                    "unexpected verified result",
                )
    return checks


def smoke(deps):
    os.environ.setdefault("BENCH_DEPS", str(deps))
    if (ROOT / "vault/v3/tools/usr/bin/iverilog").is_file():
        os.environ.setdefault("BENCH_EDA", str(ROOT / "vault/v3/tools/usr"))
    with tarfile.open(BASE / "benchmark.tar.gz", "r:gz") as arc:
        (item,) = [
            n
            for n in arc.getnames()
            if n.endswith(
                "/example_dataset/cvdp_v1.1.0_example_nonagentic_code_generation_no_commercial_with_solutions.jsonl"
            )
        ]
        ex = json.load(arc.extractfile(item))
    sv = ex["output"]["context"]["rtl/lfsr_8bit.sv"]
    tests = {"test_lfsr.py": ex["harness"]["files"]["src/test_lfsr.py"]}
    examples = {
        k: simulate(deps, s, tests, "lfsr_8bit", "test_lfsr")
        for k, s in [
            ("upstream_solution", sv),
            ("seed_fault", sv.replace("<= lfsr_seed;", "<= 8'b0;")),
            ("feedback_fault", sv.replace("q1,q2,lfsr_out[4]", "~q1,q2,lfsr_out[4]")),
        ]
    }
    require(
        examples["upstream_solution"]["status"] == "passed"
        and examples["feedback_fault"]["status"] == "rejected",
        f"example control failed {examples}",
    )
    file = f"cvdp_v1.1.0_{NON}.jsonl"
    (verified,) = CA.glob("*/" + file)
    suites = {}
    for key, p in [("nvidia", NV / file), ("chipagents", verified)]:
        files = read_split(p, SPLITS[NON])[TASK]["harness"]["files"]
        suites[key] = {
            name: files["src/" + name]
            for name in ("test_sdram_controller.py", "harness_library.py")
        }
    suites["local_command_guard"] = {"test_sdram_controller.py": GUARD}
    variants = {
        "timed_control": CONTROL,
        "internal_rename": CONTROL.replace("state", "phase"),
        "no_refresh": CONTROL.replace("age==1024", "1==0"),
        "bypass": BYPASS,
        "cke_low": CONTROL.replace("5'b10000", "5'b00000"),
        "early_refresh": CONTROL.replace("age==1024", "age==1023"),
    }
    require(len(set(variants.values())) == len(variants), "duplicate control")
    results = {
        k: {v: simulate(deps, rtl, suite) for v, rtl in variants.items()}
        for k, suite in suites.items()
    }
    for key, arms in results.items():
        require(
            arms["timed_control"]["status"] == "passed"
            and arms["cke_low"]["status"] == "rejected",
            f"failed controls in {key}: {arms}",
        )
    for variant in ["bypass", "no_refresh", "early_refresh"]:
        require(
            results["local_command_guard"][variant]["status"] == "rejected",
            "local guard missed fault",
        )
    require(
        results["local_command_guard"]["internal_rename"]["status"] == "passed",
        "internal dependency",
    )
    iv = Path(os.getenv("BENCH_EDA", "/usr")) / "bin/iverilog"
    return {
        "task": TASK,
        "example_id": ex["id"],
        "example": examples,
        "runner": "box + Icarus Verilog + cocotb 2.0.1, CPython 3.13 amd64",
        "iverilog_sha256": sha(iv),
        "sdram": results,
        "additional_verified_controls": verified_controls(),
        "control_hashes": {
            k: hashlib.sha256(v.encode()).hexdigest() for k, v in variants.items()
        },
        "guard_sha256": hashlib.sha256(GUARD.encode()).hexdigest(),
        "sdram_test_sha256": {
            suite: {k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()}
            for suite, files in suites.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fetch", "verify", "audit", "smoke"])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    items = list(assets())
    if args.mode == "fetch":
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            list(pool.map(fetch_one, items))
    report = {
        "scope": "external_corpus_and_test_quality_only",
        "official_score": False,
        "model_run": False,
        "lock": verify(items),
    }
    if args.mode in ("audit", "smoke"):
        report["audit"] = audit()
    if args.mode == "smoke":
        with tempfile.TemporaryDirectory() as tmp:
            wheels = [p for p, *_ in items if p.suffix == ".whl"]
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--isolated",
                    "--quiet",
                    "--disable-pip-version-check",
                    "--no-index",
                    "--no-deps",
                    "--no-compile",
                    "--target",
                    tmp,
                    "--python-version",
                    "3.13",
                    "--only-binary=:all:",
                    *wheels,
                ],
                check=True,
            )
            report["simulation"] = smoke(Path(tmp))
    out = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(out)
    else:
        print(out, end="")


if __name__ == "__main__":
    main()

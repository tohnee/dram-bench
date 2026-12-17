"""Audit the pinned SiliconBench tree and replay native control pairs, never a model.

Run from the repository root. No third-party task, gold code, grader, tool binary
or raw log goes into the redistributable report.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from collections import Counter
from pathlib import Path

import box

SRC = Path("vault/v3/si")
WORK = Path("vault/v5/si")
LOCK = Path("data/v3/lock.json")
SCREEN = re.compile(
    r"(?<![A-Za-z0-9])(?:DRAM|SDRAM|(?:LP|G)?DDR[0-9a-z]*|HBM[0-9a-z]*|JEDEC|"
    r"tRCD|tRP|tRAS|tRFC|tFAW|tREFI|tRRD|tCCD)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
# Manual review of every positive title / instruction screen at this commit.
MENTIONS = {
    "case_0033": "DRAM address-hash source file in build list",
    "case_20020": "cached DRAM address window behind AXI4 LLC",
    "case_21021": "external-memory AXI4 virtual FIFO commit and recovery",
    "case_24016": "DDR calibration-done signal in a CDC timing exception",
}
# Purposeful examples, not a mutually exclusive taxonomy or an estimate of prevalence.
ADJACENT = {
    "cache_and_memory_bridge": ["0033", "10004", "20009", "20017", "20020", "23014"],
    "burst_order_drain_backpressure": ["0083", "21008", "21015", "21021", "22013"],
    "sram_macro_and_atomic_access": ["1004", "23010", "23013", "25017"],
    "local_memory_secded": ["7004", "25018"],
    "reset_and_cdc": ["0013", "24001", "24016"],
}
PACKAGES = {
    "vl.whl": (
        (
            "https://files.pythonhosted.org/packages/2e/79/49c63f00bd5e1e33143c2f1b5334bb43c61f1f3bb8561e5e3085b8002f88/"
            "verilator-5.38.0-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
        ),
        "905cb9b18f09741cf310de8a9857cc79baee2e8ffe7fa91614b15299f2b2b79f",
    ),
    "suite.tgz": (
        (
            "https://github.com/YosysHQ/oss-cad-suite-build/releases/download/2026-10-30/"
            "oss-cad-suite-linux-x64-20261030.tgz"
        ),
        "62e931c7244f1671f39ee238c60a3f0aa0bb58f1a21b4b9f5e08f203a195fa6f",
    ),
    "openroad.deb": (
        (
            "https://vaultlink.precisioninno.com/api/releases/26Q2-1164-g08f67ee5ec/"
            "openroad_26Q2-1164-g08f67ee5ec_amd64-ubuntu-22.04.deb/download"
        ),
        "1fe0e084dfc67a807f31a67a8f941e8d6dc4c3242cae0bdb0a67e1dae6f1c4a6",
    ),
    "tcl.deb": (
        "https://deb.debian.org/debian/pool/main/t/tclreadline/tcl-tclreadline_2.3.8-1_amd64.deb",
        "977a25cebd0beadedadfc58527c7edbba3975e9a5ca25b5923b75cc9abb10ce3",
    ),
    "yaml.deb": (
        "https://deb.debian.org/debian/pool/main/y/yaml-cpp/libyaml-cpp0.7_0.7.0+dfsg-8+b1_amd64.deb",
        "d80c71f81907e51cb004b8f1bd3855f18d5e0c50a2724e2cef0d4142e3c3f663",
    ),
    "py310.deb": (
        (
            "https://mirror.math.princeton.edu/pub/ubuntu/pool/main/p/python3.10/"
            "libpython3.10_3.10.12-1~22.04.19_amd64.deb"
        ),
        "91f74cbade0c75ebe98b5fd48045ce5a864ab069bd42c00af1dbd8ca6ec86603",
    ),
}
CHECKS = {
    "oss-cad-suite/libexec/verilator_bin": "8af251c057fdd6aa4a06dce3666bf2d0c88d9cf34031f6f2531bed7af60e2367",
    "verilator/include/verilated.mk": "753723087037bdad766ca7b5439c3b6bbf05893cd09ca769ab63ac4489d79deb",
    "verilator/bin/verilator_bin": "301825f856c896c1423a056e69f3ce920cb5ed7695a122619145a03b374fe1cd",
    "oss-cad-suite/libexec/yosys": "9f8c253d53e83c9485b1356ec341f38e7d19b9a958a6e7d469884e78d6cf2d13",
    "oss-cad-suite/share/yosys/plugins/slang.so": "9db09219931d851901ef2d23071b7b80462472f35f11353a115b6b478b8b977b",
    "openroad/usr/bin/openroad": "585b40bf769370c0a56770c294f7103c26eff363c5b71e6e2525f39021ea69a3",
    "openroad/usr/bin/sta": "f29fb1d6a4f6e5aa8ae4ebe79874c38923dc71822439bc86dbabf0c3606db509",
}


def digest(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def install():
    WORK.mkdir(parents=True, exist_ok=True)
    for name, (url, expected) in PACKAGES.items():
        file = WORK / name
        if not file.exists():
            with tempfile.TemporaryDirectory(dir=WORK) as d:
                part = Path(d) / name
                subprocess.run(
                    ["curl", "-fsSL", "--retry", "2", url, "-o", part], check=True
                )
                if digest(part) != expected:
                    raise ValueError("package mismatch " + name)
                part.rename(file)
        if digest(file) != expected:
            raise ValueError("package mismatch " + name)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        tmp = Path(d)
        if not (WORK / "verilator").exists():
            subprocess.run(["unzip", "-q", WORK / "vl.whl", "-d", tmp], check=True)
            vl = tmp / "verilator"
            # Wheel defaults assume /etc/alternatives/c++ and python; neither is in box.
            # Disable large precompiled headers. No test or RTL content is changed.
            mk = vl / "include/verilated.mk"
            src = mk.read_text()
            src = re.sub(
                r"(?m)^CFG_CXXFLAGS_COROUTINES =.*$",
                "CFG_CXXFLAGS_COROUTINES = -fcoroutines",
                src,
            )
            src = re.sub(r"(?m)^PYTHON3 = python$", "PYTHON3 = python3", src)
            src = re.sub(r"(?m)^(CXX|LINK) = c\+\+$", r"\1 = g++", src)
            for flag in ("FAST", "SLOW"):
                src = src.replace(" $(VK_PCH_H)." + flag.lower() + ".gch\n", "\n")
                src = src.replace(" $(VK_PCH_I_" + flag + ") -c", " -c")
            mk.write_text(src)
            if digest(mk) != CHECKS["verilator/include/verilated.mk"]:
                raise ValueError("unexpected Verilator make configuration")
            (vl / "share").mkdir()
            (vl / "share/verilator").symlink_to("..")
            vl.rename(WORK / "verilator")
        if not (WORK / "oss-cad-suite").exists():
            subprocess.run(["tar", "xzf", WORK / "suite.tgz", "-C", tmp], check=True)
            (tmp / "oss-cad-suite").rename(WORK / "oss-cad-suite")
        if not (WORK / "openroad").exists():
            for name in PACKAGES:
                if name.endswith(".deb"):
                    subprocess.run(
                        ["dpkg-deb", "-x", WORK / name, tmp / "openroad"], check=True
                    )
            (tmp / "openroad").rename(WORK / "openroad")


def catalog():
    from assets import normalized

    lock = json.loads(LOCK.read_text())["git"]["si"]
    archive = SRC.parent / lock["path"]
    if normalized(archive) != lock["tree"] or not SRC.is_dir():
        raise ValueError("expected the locked SiliconBench source tree")
    files = set()
    with tarfile.open(archive) as source:
        for entry in source:
            if not entry.isfile():
                continue
            path = SRC / entry.name.partition("/")[2]
            files.add(path)
            if (
                digest(path)
                != hashlib.file_digest(source.extractfile(entry), "sha256").hexdigest()
            ):
                raise ValueError("source drift " + str(path))
    found = set()
    for path in SRC.rglob("*"):
        if path.is_symlink():
            raise ValueError("unexpected upstream symlink")
        if not path.is_dir():
            found.add(path)
    if files != found:
        raise ValueError("unexpected upstream files")
    index = json.loads(Path("data/v3/index.json").read_text())["siliconbench"]
    rows = []
    for path in sorted((SRC / "tasks").glob("*/task.toml")):
        task = path.parent
        cfg = tomllib.loads(path.read_text())
        m = cfg["metadata"]
        sb = cfg["siliconbench"]
        prompt = task / "instruction.md"
        edits = sb["allowed_edits"]
        if task.name != m["task_id"] or not edits or len(set(edits)) != len(edits):
            raise ValueError(task.name)
        for file in [
            "tests/test.sh",
            "tests/private/grader/run.py",
            "tests/private/policy_filter.py",
            "solution/solve.sh",
        ] + [
            base + "/" + edit
            for base in ("environment/public", "solution/gold")
            for edit in edits
        ]:
            if not (task / file).is_file() or (task / file).is_symlink():
                raise ValueError(f"missing or linked {task.name}/{file}")
        row = {
            "id": task.name,
            "repo": m["repository"],
            "stage": m["eda_stage"],
            "seeds": sb["grading_seeds"],
            "prompt_sha256": digest(prompt),
        }
        if row not in index:
            raise ValueError("index mismatch " + task.name)
        terms = sorted(
            set(SCREEN.findall((m["title"] + "\n" + prompt.read_text()).lower()))
        )
        rows.append(
            dict(
                **row,
                pdk=sb["pdk_id"],
                edit_files=len(edits),
                license_paths=sorted(
                    str(p.relative_to(task / "environment/public"))
                    for p in (task / "environment/public").rglob("*")
                    if p.is_file() and p.name.lower().startswith(("license", "copying"))
                ),
                terms=terms,
                openroad_reference="openroad"
                in (task / "tests/private/grader/run.py").read_text().lower(),
            )
        )
    if (
        len(rows) != len(index)
        or len(rows) != 94
        or {r["id"] for r in rows if r["terms"]} != MENTIONS.keys()
    ):
        raise ValueError("review the new task inventory before reusing labels")
    return rows


def mounts():
    return [
        (WORK / "openroad", "/o"),
        (SRC / "environments/pdk/Nangate45", "/Nangate45"),
        (WORK / "verilator", "/verilator"),
        (WORK / "oss-cad-suite", "/oss-cad-suite"),
    ]


def environment():
    os.environ.setdefault("BENCH_EDA", str(Path("vault/v3/tools/usr").resolve()))
    for file, expected in CHECKS.items():
        if digest(WORK / file) != expected:
            raise ValueError("unexpected EDA binary or compiler config " + file)
    box.preflight()
    command = r"""
        iverilog -V > /tmp/iv 2>&1
        grep 'Icarus Verilog version 13.0' /tmp/iv | head -1
        /verilator/bin/verilator --version
        /oss-cad-suite/bin/yosys -m slang -p 'help read_slang' >/tmp/ys
        grep -Fq 'read_slang [options]' /tmp/ys
        /oss-cad-suite/bin/yosys -V
        export LD_LIBRARY_PATH=/o/usr/lib/x86_64-linux-gnu:/o/opt/or-tools/lib
        /o/usr/bin/openroad -version
        /o/usr/bin/sta -version
        g++ -dumpfullversion
        python3 -V
        /oss-cad-suite/bin/verilator --version
    """
    check = box.run(["bash", "-ec", command], mounts=mounts(), leaf=False)
    lines = [x.strip() for x in check.stdout.splitlines()]
    if (
        check.returncode
        or len(lines) != 8
        or not all(
            lines[i].startswith(v)
            for i, v in [
                (0, "Icarus Verilog version 13.0"),
                (2, "Yosys 0.70+286"),
                (3, "26Q2-1164-g08f67ee5ec"),
                (4, "3.1.0"),
                (7, "Verilator 5.053"),
            ]
        )
    ):
        raise RuntimeError("EDA probe failed " + str(lines) + check.stderr[:200])
    return dict(
        zip(
            [
                "icarus",
                "verilator_wheel_5.38.0",
                "yosys",
                "openroad",
                "opensta",
                "g++",
                "python",
                "verilator_oss_cad_suite",
            ],
            lines,
        )
    )


SCRIPT = r"""
mkdir -p /tmp/eda/iverilog-v13/bin /tmp/eda/bin
ln -s /eda/bin/iverilog /eda/bin/vvp /tmp/eda/iverilog-v13/bin/
ln -s /verilator /tmp/eda/verilator-v5.038
ln -s /oss-cad-suite /tmp/eda/oss-cad-suite
export SILICONBENCH_TOOLS=/tmp/eda
export SILICONBENCH_NANGATE45=/Nangate45
export MAKEFLAGS=-j1
for t in openroad sta;do
    printf '#!/bin/bash\nexport LD_LIBRARY_PATH=/o/usr/lib/x86_64-linux-gnu:/o/opt/or-tools/lib\nexec /o/usr/bin/%s "$@"\n' "$t" >/tmp/eda/bin/$t
    chmod +x /tmp/eda/bin/$t
done
bash /case/tests/test.sh /work/public /tmp/log >/tmp/traces
python3 -I - <<'EB'
import pathlib,json
d = pathlib.Path('/tmp/log')
print(json.dumps({p.name:p.read_text() for p in d.glob('*.json') if not p.is_symlink() and p.is_file()}))
EB
"""


def native(task_id, gold):
    task = SRC / "tasks" / task_id
    cfg = tomllib.loads((task / "task.toml").read_text())
    public = task / "environment/public"
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        stage = Path(tmp)
        shutil.copytree(public, stage / "public")
        if gold:
            for path in cfg["siliconbench"]["allowed_edits"]:
                shutil.copyfile(task / "solution/gold" / path, stage / "public" / path)
        run = box.run(
            ["bash", "-ec", SCRIPT],
            stage,
            leaf=False,
            big_rtl=True,
            timeout=cfg["verifier"]["timeout_sec"],
            mounts=mounts()
            + [(task / "tests", "/case/tests"), (public, "/case/environment/public")],
        )
        if run.returncode:
            raise RuntimeError("no native report " + task_id + " " + run.stderr[:160])
        return json.loads(run.stdout)


def read_log(row, logs):
    """Cross-check original seed filenames and raw records before publishing digests."""
    report = json.loads(logs["reward.json"])
    if report.get("task_id") != row["id"] or report.get("verdict") not in (
        "PASS",
        "FAIL",
    ):
        raise ValueError("wrong task or verdict")
    positive = report["verdict"] == "PASS"
    if any(
        type(report.get(k)) not in (int, float) or report[k] != int(positive)
        for k in ("reward", "score")
    ):
        raise ValueError("inconsistent native score")
    names = sorted(k for k in logs if k != "reward.json")
    expect = row["seeds"]
    if len(set(expect)) != len(expect) or not expect:
        raise ValueError("bad seed plan")
    expected_names = [f"result_seed_{s}.json" for s in expect]
    if (
        not names
        or names != expected_names[: len(names)]
        or (positive and names != expected_names)
    ):
        raise ValueError("incomplete or wrong native seed logs")
    records = report.get("seed_results")
    if not isinstance(records, list) or len(records) != len(names):
        raise ValueError("seed count mismatch")
    seeds = []
    for i, (name, record) in enumerate(zip(names, records)):
        raw = logs[name]
        if record != json.loads(raw) or record.get("seed", expect[i]) != expect[i]:
            raise ValueError("seed data mismatch")
        if record.get("verdict") != (
            "PASS" if positive or i < len(names) - 1 else "FAIL"
        ):
            raise ValueError("unexpected or broken seed outcome")
        seeds.append(
            {
                "seed": expect[i],
                "verdict": record["verdict"],
                "stage": record.get("stage"),
                "sha256": hashlib.sha256(raw.encode()).hexdigest(),
            }
        )
    if not positive and report.get("stage") != seeds[-1]["stage"]:
        raise ValueError("stage mismatch")
    return {
        "verdict": report["verdict"],
        "seeds": seeds,
        "reward_sha256": hashlib.sha256(logs["reward.json"].encode()).hexdigest(),
    }


def pair(row, starter, gold):
    a, b = read_log(row, starter), read_log(row, gold)
    reason = json.loads(starter["reward.json"]).get("reason", "")
    stage = a["seeds"][-1]["stage"]
    # A genuine behavioral counterexample or a specific elaboration diagnostic.
    # Distinguish simulator watchdogs from host timeouts and broken toolchains.
    meaningful = (
        bool(reason.strip())
        and stage in {"functional", "behavior"}
        and not re.search(
            r"command .*timed out|timed out after|file size limit exceeded|bad_alloc|"
            r"no such file|not found|inconsistent path|compilation failed|compile failed|"
            r"lint/port check failed|no space left|permission denied",
            reason,
            re.IGNORECASE,
        )
    )
    if stage == "synthesis" and re.search(
        r"[.]sv:\d+: ERROR: value must be positive", reason
    ):
        meaningful = True
    ok = a["verdict"] == "FAIL" and b["verdict"] == "PASS" and meaningful
    return {"state": "paired" if ok else "unresolved", "starter": a, "gold": b}


def logpath(task_id, gold):
    return WORK / f"{task_id}.{gold}.json"


def reviewed(row):
    """Predefined coverage expansion: no OpenROAD reference or a DRAM screen match."""
    return not row["openroad_reference"] or row["id"] in MENTIONS


def summarize(rows, versions, selected=None):
    for row in rows:
        paths = [logpath(row["id"], g) for g in (False, True)]
        if (selected is not None and row["id"] not in selected) or not any(
            p.exists() for p in paths
        ):
            row["state"] = "not_run"
        elif not all(p.exists() for p in paths):
            row["state"] = "incomplete_pair"
        else:
            row.update(pair(row, *(json.loads(p.read_text()) for p in paths)))
    counts = {
        stage: dict(Counter(r["state"] for r in rows if r["stage"] == stage))
        for stage in sorted({r["stage"] for r in rows})
    }
    lock = json.loads(LOCK.read_text())["git"]["si"]
    return {
        "scope": "native_controls_only",
        "model_score": None,
        "source": lock["repository"],
        "revision": lock["revision"],
        "normalized_tree_sha256": lock["tree"],
        "tools": versions,
        "tool_sha256": CHECKS,
        "tasks": len(rows),
        "repositories": len({r["repo"] for r in rows}),
        "by_stage": counts,
        "control_states": dict(Counter(r["state"] for r in rows)),
        "gold_pass_seeds": sum(
            s["verdict"] == "PASS"
            for r in rows
            for s in r.get("gold", {}).get("seeds", [])
        ),
        "controls_review_subset": [r["id"] for r in rows if reviewed(r)],
        "source_license_at_documented_path": sum(
            "code/LICENSE" in r["license_paths"] for r in rows
        ),
        "manual_screen": MENTIONS,
        "direct_jedec_tasks_identified": [],
        "adjacent_examples": {k: ["case_" + i for i in v] for k, v in ADJACENT.items()},
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["catalog", "install", "run", "report"])
    parser.add_argument(
        "--case", action="append", help="case_0013 etc. Repeat to select more tasks."
    )
    parser.add_argument(
        "--all", action="store_true", help="Run all 94. Default runs stage 1 only."
    )
    parser.add_argument(
        "--reviewed", action="store_true", help="34 tasks in the local controls review"
    )
    parser.add_argument("--out", type=Path, default=WORK / "report.json")
    args = parser.parse_args()
    if args.action != "run" and (args.case or args.all or args.reviewed):
        parser.error("task selection only applies to run")
    if args.action == "install":
        install()
        print(environment())
        return
    rows = catalog()
    if args.action == "catalog":
        print(Counter(r["stage"] for r in rows), MENTIONS)
        return
    versions = environment()
    selected = None
    if args.action == "run":
        ids = {r["id"] for r in rows}
        selected = set(args.case or []) or {
            r["id"]
            for r in rows
            if args.all
            or (reviewed(r) if args.reviewed else r["stage"].startswith("stage1"))
        }
        if not selected <= ids or sum([bool(args.case), args.all, args.reviewed]) > 1:
            parser.error("invalid task selection")
        for task_id in sorted(selected):
            for gold in (True, False):
                logpath(task_id, gold).unlink(missing_ok=True)
            for gold in (True, False):
                file = logpath(task_id, gold)
                print(task_id, "gold" if gold else "starter", flush=True)
                data = native(task_id, gold)
                file.write_text(json.dumps(data) + "\n")
    report = summarize(rows, versions, selected)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(report["by_stage"])


if __name__ == "__main__":
    main()

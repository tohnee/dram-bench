"""Public window monitor DV challenge. Local truth remains outside the sandbox."""

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import box

BASE = Path(__file__).with_suffix("")
TASK = ROOT / "data/v5/monitor-task.md"
SEED = 20261217
CLOCKS = (750, 1250)
# Each line is the numeric encoding of {rst, cmd, bank}.
RESET, NOP, ACT, RD, PRE, REF = 32, 0, 4, 8, 12, 16
# Columns are RP, RCD, RAS, RRD, W, RFC, G. Fixed independently of reference RTL.
LIMITS = {750: (5, 4, 8, 3, 10, 6, 32), 1250: (3, 2, 5, 2, 7, 4, 19)}


def expected(sequence, ck):
    """Scan accepted ACT/PRE history; compute outstanding service from elapsed epochs."""
    rp, rcd, ras, rrd, w, rfc, g = LIMITS[ck]
    out = []
    if not sequence or sequence[0] < RESET:
        raise ValueError("need reset")
    for value in sequence:
        cmd, b = (value & 31) // 4, value % 4
        if type(value) != int or not (0 <= value <= 51 and cmd <= 4):
            raise ValueError("bad pins")
        if value >= RESET:
            start = len(out)
            acts, pre, refresh = [], [], []
            active = {}
            out.append(0)
            continue
        t = len(out) - start
        if t > 4096:
            raise ValueError("trace too long")
        owed = t // g - len(refresh)
        bits = [
            (cmd == 1 and b in active)
            or (cmd in (2, 3) and b not in active)
            or (cmd == 4 and bool(active)),
            any(
                (cmd == 4 or (cmd == 1 and k == b)) and t - u < rp
                for u, k in reversed(pre)
            ),
            cmd == 2 and b in active and t - active[b] < rcd,
            cmd == 3 and b in active and t - active[b] < ras,
            cmd == 1 and any(k != b and t - u < rrd for u, k in reversed(acts)),
            cmd == 1 and sum(u >= t - w + 1 for u, k in acts) >= 2,
            cmd != 0 and bool(refresh) and t - refresh[-1] < rfc,
            cmd == 4 and owed == 0,
        ]
        mask = sum(int(v) << i for i, v in enumerate(bits))
        if mask == 0:
            if cmd == 1:
                acts.append((t, b))
                active[b] = t
            elif cmd == 3:
                pre.append((t, b))
                del active[b]
            elif cmd == 4:
                refresh.append(t)
        out.append(mask | (256 if t // g - len(refresh) >= 2 else 0))
    return out


def directed(ck):
    """Every directed trace carries a hand-written expected last edge."""
    rp, rcd, ras, rrd, w, rfc, g = LIMITS[ck]
    for delta in (-1, 0, 1):
        early = int(delta < 0)
        for name, events, bit in [
            ("rp_bank", {1: ACT, 1 + ras: PRE, 1 + ras + rp + delta: ACT}, 1),
            ("rp_ref", {1: ACT + 2, g: PRE + 2, g + rp + delta: REF}, 1),
            ("rcd", {1: ACT, 1 + rcd + delta: RD}, 2),
            ("ras", {1: ACT, 1 + ras + delta: PRE}, 3),
            ("rrd", {1: ACT + 2, 1 + rrd + delta: ACT}, 4),
            ("window", {1: ACT, 1 + rrd: ACT + 1, 1 + w + delta: ACT + 2}, 5),
            ("rfc", {g: REF, g + rfc + delta: ACT + 1}, 6),
            ("first_payment", {g + delta: REF}, 7),
        ]:
            yield name + str(delta), events, early << bit
        yield "debt" + str(delta), {2 * g + delta: NOP}, (1 - early) << 8
    yield "state", {1: RD}, 1
    yield "same_bank", {1: ACT, 2: ACT}, 1
    yield "three_reasons", {1: ACT, 1 + rrd: ACT + 1, 2 + rrd: ACT}, 49
    yield "premature_ref", {1: ACT, 1 + rrd: ACT + 1, 1 + ras: PRE, 2 + ras: REF}, 131
    yield "rejected_pre", {1: ACT, 2: PRE, 1 + rcd: RD}, 0
    yield "rejected_refresh", {g: ACT, 2 * g: REF}, 257
    yield "payment_at_alarm", {2 * g: REF}, 0
    yield "debt_survives_one_payment", {3 * g: REF}, 256
    yield "late_then_paid", {3 * g: REF, 3 * g + rfc: REF}, 0
    yield "alarm_does_not_block", {2 * g: ACT, 2 * g + rcd: RD}, 256
    yield "no_early_credit", {g - 1: REF, g: REF}, 0
    yield "payment_after_open", {g: ACT, g + ras: PRE, g + ras + rp: REF}, 0
    yield "rst_interrupt", {1: ACT, 2 * g: RESET + REF + 3, 2 * g + 1: RD}, 1
    yield "cooldown_rerequest", {g: REF, g + 1: REF}, 192


def vectors(seed):
    if type(seed) != int or not 0 <= seed < 2**64:
        raise ValueError("bad seed")
    stream = []
    for ck in CLOCKS:
        for name, events, target in directed(ck):
            row = [RESET] + [events.get(t, NOP) for t in range(1, max(events) + 1)]
            if expected(row, ck)[-1] != target:
                raise ValueError((ck, name))
            stream += row
    rng = random.Random(seed)
    for length in [37, 101, 337, 855, 4096]:
        stream.append(RESET + rng.randrange(20))
        stream += [
            rng.choice([NOP, NOP, NOP, ACT, RD, PRE, PRE, REF]) + rng.randrange(4)
            for _ in range(length)
        ]
    return stream


def validate(source):
    # Keep untrusted submissions away from compiler directives, hierarchy,
    # simulation controls and output. Reject non-ASCII tokens outside comments.
    if len(source.encode()) > 65536:
        raise ValueError("size")
    code = re.sub(r"/\*.*?\*/|//[^\r\n]*", " ", source, flags=re.DOTALL)
    if not code.isascii() or re.search(r'[^\x20-\x7e\t\n\r]|[.$\\\x60"]', code):
        raise ValueError("illegal token")
    if code.count("#") != 1 or not re.match(
        r"^\s*module\s+window_monitor\s*#\s*\(", code
    ):
        raise ValueError("interface")
    if (
        len(re.findall(r"\bmodule\b", code)) != 1
        or len(re.findall(r"\bendmodule\b", code)) != 1
        or not re.search(r"\bendmodule\s*$", code)
    ):
        raise ValueError("single module required")
    if re.search(
        r"\b(initial|final|force|release|bind|fork|join|real|primitive|assert|wait|program|class|package|specify|interface|import|export|alias|defparam|inout|negedge|always_latch)\b",
        code,
    ):
        raise ValueError("outside task subset")
    if not re.search(r"@\s*\(\s*posedge\s+clk\s*\)", code):
        raise ValueError("registered implementation required")


def parse(text, n):
    lines = text.splitlines()
    if len(lines) != n + 1 or lines[-1] != f"END {n}":
        raise ValueError("missing or extra records")
    seen = {k: [] for k in CLOCKS}
    for idx, line in enumerate(lines[:-1]):
        m = re.fullmatch(r"E ([0-9]+) ([01]{9}) ([01]{9})", line)
        if not m or m.group(1) != str(idx):
            raise ValueError(f"bad or unknown record {idx}")
        for ck, s in zip(CLOCKS, m.groups()[1:]):
            seen[ck].append(int(s, 2))
    return seen


def simulate(source, seq):
    validate(source)
    eda = Path(os.environ.get("BENCH_EDA", ROOT / "vault/v3/tools/usr")).resolve()
    if not all((eda / "bin" / name).is_file() for name in ("iverilog", "vvp")):
        raise RuntimeError("Icarus missing. Prepare v3 tools before grading.")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "entry.sv").write_text(source)
        (p / "tb.sv").write_bytes((BASE / "testbench.sv").read_bytes())
        (p / "stim").write_text("".join(f"{v}\n" for v in seq))
        job = "iverilog -g2012 -s stimulus_driver -o /tmp/a entry.sv tb.sv && exec vvp /tmp/a"
        (p / "empty").mkdir()
        with patch.dict(os.environ, BENCH_DEPS=str(p / "empty"), BENCH_EDA=str(eda)):
            proc = box.run(["bash", "-ec", job], p, leaf=False, timeout=10)
        if proc.returncode in (126, 127):
            raise RuntimeError("Icarus runtime unavailable")
        if "expects" in proc.stderr and "Port " in proc.stderr:
            raise ValueError("port width mismatch")
        if proc.returncode:
            raise ValueError("compile or simulation failed: " + proc.stderr[-300:])
        return parse(proc.stdout, len(seq))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def trial(raw, seq, gold):
    report = {"sha256": digest(raw), "passed": False}
    try:
        seen = simulate(raw.decode("utf-8"), seq)
    except (ValueError, subprocess.TimeoutExpired) as e:
        report["error"] = str(e)[:400]
        return report
    errors = []
    for ck in CLOCKS:
        for i, (s, t) in enumerate(zip(seen[ck], gold[ck], strict=True)):
            if s != t:
                errors.append({"ck_ps": ck, "edge": i, "expected": t, "observed": s})
    return {
        **report,
        "passed": not errors,
        "mismatches": len(errors),
        "first": errors[0] if errors else None,
    }


MUTATIONS = {
    "round_min_down": ("ps + CK_PS - 1", "ps"),
    "round_max_up": ("24500 / CK_PS", "(24500+CK_PS-1) / CK_PS"),
    "miss_state": ("m[0] = opened[bank];", "m[0] = 0;"),
    "rp_only_selected": ("now - pre_time[i] < RP", "now - pre_time[bank] < RP"),
    "late_rcd": ("< RCD;", "<= RCD;"),
    "early_pre": ("< RAS;", "< RAS-1;"),
    "miss_bank_gap": ("i != bank &&", "1'b0 &&"),
    "off_by_one_window": ("< W;", "<= W;"),
    "short_cooldown": ("< RFC;", "< RFC-1;"),
    "pay_in_advance": ("m[7] = due == 0;", "m[7] = 0;"),
    "alarm_before_payment": (
        "m[8] = due >= 2;",
        "m[8] = (debt + (countdown == 1)) >= 2;",
    ),
    "commit_rejected": ("if (m[7:0] == 0)", "if (1)"),
    "alarm_rejects_act": (
        "if (m[7:0] == 0)",
        "if (m[7:0] == 0 && (due < 2 || cmd != 1))",
    ),
}


def suite(seed=SEED, candidate=None):
    seq = vectors(seed)
    gold = {k: expected(seq, k) for k in CLOCKS}
    report = {
        "task": "synthetic-dv-window-v1",
        "task_sha256": digest(TASK.read_bytes()),
        "seed": seed,
        "eligible_for_benchmark_gold": False,
        "official_clause_coverage": None,
        "production_authorized": False,
        "stimulus_sha256": digest(bytes(seq)),
        "edges_per_clock": len(seq),
        "checks": 2 * len(seq),
        "clock_ps": list(CLOCKS),
    }
    if candidate is not None:
        if not trial((BASE / "reference.sv").read_bytes(), seq, gold)["passed"]:
            raise RuntimeError("reference failed, candidate score withheld")
        return {**report, "submission": trial(candidate, seq, gold)}
    report.update(
        model_score=None,
        hand_witnesses=sum(len(list(directed(k))) for k in CLOCKS),
        coverage={
            str(k): {
                "multi_bit": sum(m.bit_count() > 1 for m in y),
                "bit_hits": [sum(bool(m >> bit & 1) for m in y) for bit in range(9)],
            }
            for k, y in gold.items()
        },
    )
    code = (BASE / "reference.sv").read_text()
    report["reference"] = trial(code.encode(), seq, gold)
    if not report["reference"]["passed"]:
        raise RuntimeError(report["reference"])
    report["mutants"] = {}
    for label, (before, after) in MUTATIONS.items():
        if code.count(before) != 1:
            raise ValueError("patch " + label)
        result = trial(code.replace(before, after).encode(), seq, gold)
        if result.get("mismatches", 0) == 0:
            raise RuntimeError((label, result))
        report["mutants"][label] = result
    report["mutants_killed"] = len(report["mutants"])
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("audit", "grade"))
    p.add_argument("file", nargs="?", type=Path)
    p.add_argument("--seed", type=int, default=SEED)
    args = p.parse_args()
    if (args.mode == "grade") != (args.file is not None):
        p.error("grade requires exactly one candidate")
    raw = None
    if args.file:
        if (
            args.file.is_symlink()
            or not args.file.is_file()
            or args.file.stat().st_size > 65536
        ):
            p.error("need one regular file up to 64 KiB")
        raw = args.file.read_bytes()
    result = suite(args.seed, raw)
    print(json.dumps(result, indent=2))
    if raw is not None and not result["submission"]["passed"]:
        sys.exit(1)

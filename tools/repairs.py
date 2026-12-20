"""Localized repair track. Real pinned repository checkout + held-back upstream test patch.
The candidate sees the issue and numbered context from the defective source only.
"""

import argparse
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import box
from assets import valid
from export import root

PANEL = root / "data/v2/repairs.json"


def unpack(case, vault, d):
    arc = Path(vault) / "repos" / (case["id"] + ".tar.gz")
    if not valid(arc, case["archive"]):
        raise ValueError("Missing or invalid archive " + case["id"])
    with tarfile.open(arc) as f:
        if f.pax_headers.get("comment") != case["revision"]:
            raise ValueError("wrong base")
        f.extractall(d, filter="data")
    (src,) = Path(d).iterdir()
    return src


def edits(text, response):
    obj = json.loads(response)
    if type(obj) != list or not 1 <= len(obj) <= 16:
        raise ValueError("need array")
    lines = text.splitlines()
    last = len(lines) + 1
    for e in sorted(obj, key=lambda e: e[0], reverse=True):
        start, end, replacement = e
        if (
            type(start) != int
            or type(end) != int
            or not (1 <= start <= end < last)
            or type(replacement) != str
            or len(replacement) > 8192
        ):
            raise ValueError("invalid ranges")
        lines[start - 1 : end] = replacement.splitlines()
        last = start
    return "\n".join(lines) + "\n"


def context(text, patch):
    lines = text.splitlines()
    indices = set()
    for n, count in re.findall(r"^@@ -(\d+)(?:,(\d+))? ", patch, re.M):
        i = int(n)
        indices.update(
            range(max(1, i - 36), min(len(lines), i + int(count or 1) + 36) + 1)
        )
    if len(lines) < 155:
        indices = set(range(1, len(lines) + 1))
    if not indices:
        raise ValueError("no context")
    return "\n".join(f"{i}|{lines[i - 1]}" for i in sorted(indices))


def prompt(case, base):
    excerpt = context(base, case["fix"])
    return (
        "Fix this Python repository issue in the named file. You receive numbered excerpts, not necessarily the whole file. Use only the reported one-based lines, preserve indentation. Return one JSON array of [first,last,replacement_string] edits, inclusive non-overlapping original ranges. To insert, replace one line including the original content. Empty string deletes. No tests or markdown.\n"
        + case["issue"]
        + "\nFile: "
        + case["source"]
        + "\n"
        + excerpt
    )


def apply(src, diff):
    r = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", "-"],
        input=diff,
        text=True,
        cwd=src,
        capture_output=True,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": "/nonexistent",
            "GIT_CONFIG_NOSYSTEM": "1",
        },
        timeout=12,
    )
    if r.returncode:
        raise RuntimeError(r.stderr[:450])


def test(case, vault, mode="candidate", answer=None, verbose=False):
    with tempfile.TemporaryDirectory() as d:
        # Resolve only the trusted temporary parent (macOS /var -> /private/var).
        parent = Path(d).resolve(strict=True)
        src = unpack(case, vault, parent)
        target = Path(case["source"])
        fp = src / target
        if (
            src.parent != parent or target.is_absolute() or ".." in target.parts
            or fp.resolve() != fp or not fp.is_file()
        ):
            raise ValueError("invalid target")
        base = fp.read_text()
        if mode == "prompt":
            return prompt(case, base)
        apply(src, case["tests"])
        if mode == "reference":
            apply(src, case["fix"])
        elif mode == "candidate":
            try:
                changed = edits(base, answer)
                if changed == base:
                    return dict(state="unchanged")
                fp.write_text(changed)
            except (ValueError, KeyError, IndexError, TypeError, RecursionError):
                return dict(state="format")
        elif mode != "base":
            raise ValueError("mode")
        return run_tests(case, src, mode, verbose)


def run_tests(case, src, mode, verbose=False):
    args = [
        "python3",
        "-S",
        "-m",
        "pytest",
        "-q",
        "-rA",
        "-c",
        "/dev/null",
        "--rootdir=/work",
        "--tb=line",
        "--color=no",
        "-p",
        "no:cacheprovider",
        *case["test_files"],
    ]
    if case["repo"] == "fabfuel/circuitbreaker":
        args[4:4] = ["-p", "pytest_mock", "-p", "pytest_asyncio.plugin"]
    try:
        r = box.run(args, src, timeout=45)
    except subprocess.TimeoutExpired:
        return dict(state="timeout")
    if verbose:
        print(
            case["id"],
            mode,
            (r.stdout + r.stderr)[-870:],
            file=sys.stderr,
            flush=True,
        )
    passed = set(re.findall("^PASSED (.+)$", r.stdout, re.M))
    failed = set(re.findall("^FAILED (.*?)(?: - .*)?$", r.stdout, re.M))
    f, p = set(case["fail_to_pass"]), set(case["pass_to_pass"])
    ready = r.returncode in (0, 1) and p <= passed and f <= passed | failed
    success = r.returncode == 0 and bool(f) and f | p <= passed
    return dict(
        state="pass"
        if success
        else "regression"
        if not p <= passed
        else "tests_failed"
        if r.returncode == 1
        else "harness_error",
        passed=len(passed),
        failed=len(failed),
        f2p=len(f & passed),
        p2p=len(p & passed),
        expected_f2p=len(f),
        expected_p2p=len(p),
        negative_detected=bool(ready and f <= failed and r.returncode == 1),
    )


def controls(cases, vault, verbose=False):
    log = {}
    for x in cases:
        a = test(x, vault, "base", verbose=verbose)
        b = test(x, vault, "reference", verbose=verbose)
        log[x["id"]] = dict(
            base=a, reference=b, valid=a["negative_detected"] and b["state"] == "pass"
        )
        print(
            x["id"],
            log[x["id"]]["valid"],
            a["state"],
            b["state"],
            file=sys.stderr,
            flush=True,
        )
    return log


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vault", type=Path, default=root / "vault/v2")
    parser.add_argument("--panel", type=Path, default=PANEL)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--id")
    args = parser.parse_args()
    rows = [
        c
        for c in json.loads(args.panel.read_text())
        if args.id is None or c["id"] == args.id
    ]
    if not rows:
        parser.error("empty selection")
    log = controls(rows, args.vault, args.debug)
    print(json.dumps(log, indent=1))
    if any(not t["valid"] for t in log.values()):
        sys.exit(1)

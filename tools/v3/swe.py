"""Unlocalized repository navigation and repair. Full upstream projects, no gold hints."""

import json, tempfile, shutil
from pathlib import Path
from repairs import unpack, apply, run_tests

BASE = Path("vault/v3")


def cases():
    return json.loads(Path("data/v3/swe.json").read_text())


def prepare(row, dest):
    root = Path(dest)
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        src = unpack(row, BASE, d)
        shutil.copytree(src, root / "tree", symlinks=True)
    (root / "issue.txt").write_text(row["issue"] + "\n")


def patch(src, case, edits):
    if type(edits) != dict or not 1 <= len(edits) <= 12:
        raise ValueError("empty or malformed patch")
    for file, commands in edits.items():
        target = src / file
        if not (
            target.resolve() == target
            and target.is_relative_to(src)
            and target.is_file()
            and target.suffix == ".py"
            and Path(file).parts[0] == case["repo"].split("/")[1]
            and not any(
                s in ("tests", "test", "conftest.py", "__pycache__")
                for s in Path(file).parts
            )
        ):
            raise ValueError("production paths only")
        base = target.read_text()
        s = base
        if type(commands) != list or len(commands) > 35:
            raise ValueError("format")
        for pair in commands:
            if (
                type(pair) != list
                or len(pair) != 2
                or not all(type(x) == str and len(x) < 24000 for x in pair)
            ):
                raise ValueError("format")
            old, new = pair
            if not old or s.count(old) != 1:
                raise ValueError("context does not match exactly once")
            s = s.replace(old, new, 1)
        if base == s:
            raise ValueError("unchanged")
        target.write_text(s)


def grade(case, mode, answer=None, verbose=False):
    with tempfile.TemporaryDirectory() as d:
        src = unpack(case, BASE, d)
        if mode == "candidate":
            try:
                patch(src, case, answer)
            except (ValueError, TypeError, IndexError, KeyError) as ex:
                return dict(state="format", reason=str(ex)[:100])
        elif mode == "reference":
            apply(src, case["fix"])
        elif mode != "base":
            raise ValueError(mode)
        apply(src, case["tests"])
        return run_tests(case, src, mode, verbose)

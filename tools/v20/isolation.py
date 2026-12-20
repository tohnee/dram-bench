"""Replay the reference through the same restricted path as each SI candidate."""

import json
from concurrent.futures import ThreadPoolExecutor

from .native import Blocked, evaluate
from .source import DATA, bank, load, need, public


def compare_sandbox(out, jobs=2):
    cards = bank()
    keys = ["silicon/case_0013"] + load(DATA / "small-silicon.json")

    def check(key):
        card = cards[key]
        root = card[2] / "solution/gold"
        files = {
            p: (root / p).read_text()
            for p in public(card)["paths"]
            if (root / p).is_file()
        }
        need(files)
        try:
            result = evaluate(card, files)
        except Blocked as e:
            result = {"status": str(e)}
        return {"id": key, **result}

    from concurrent.futures import as_completed

    with out.open("x") as f, ThreadPoolExecutor(jobs) as pool:
        for task in as_completed(pool.submit(check, k) for k in keys):
            r = task.result()
            print(json.dumps(r), file=f, flush=True)
            print(r["id"], r["status"], r.get("stage"), r.get("passed"), flush=True)


def recheck(home, out, seconds=1400):
    """Only re-run verification of stored first answers. Never replace a submission."""
    import time

    from .receipt import read_codex
    from .source import digest

    cards = bank()
    keys = load(DATA / "small-silicon.json")
    end = time.monotonic() + seconds

    def score(k):
        while not (home / (digest(k) + ".response")).is_file():
            if time.monotonic() > end:
                return None
            time.sleep(4)
        return read_codex(home, k, cards[k])

    from concurrent.futures import as_completed

    with out.open("x") as f, ThreadPoolExecutor(2) as pool:
        for task in as_completed(pool.submit(score, k) for k in keys):
            r = task.result()
            if r:
                print(json.dumps(r), file=f, flush=True)
                print(r["id"], r["status"], r.get("stage"), r.get("passed"), flush=True)


def serial_silicon(home, dest):
    """Second verification of the first submissions. No shared compiler scratch dir."""
    import os

    from .receipt import read_codex
    from .source import V

    cards = bank()
    orig = os.environ.get("SILICONBENCH_TOOLS")
    try:
        with dest.open("x") as f:
            for k in ["silicon/case_0013"] + load(DATA / "small-silicon.json"):
                private = V / "isolated-tools" / "private-tmp"
                if k == "silicon/case_0045" and private.exists():
                    os.environ["SILICONBENCH_TOOLS"] = str(private)
                elif orig is None:
                    os.environ.pop("SILICONBENCH_TOOLS", None)
                else:
                    os.environ["SILICONBENCH_TOOLS"] = orig
                row = read_codex(home, k, cards[k])
                need(row and row["submitted"])
                print(json.dumps(row), file=f, flush=True)
                print(k, row["status"], row.get("passed"), flush=True)
    finally:
        if orig is None:
            os.environ.pop("SILICONBENCH_TOOLS", None)
        else:
            os.environ["SILICONBENCH_TOOLS"] = orig

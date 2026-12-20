"""Grade the two named supplementary batches as individual receipts arrive.

No resampling, generation, retries, or inference. Only non-ChipBench tasks here.
"""

import time
from pathlib import Path

from . import receipt
from .source import DATA, bank, digest, load, need, save


def available(home, dest, wait_seconds=0):
    tasks = bank()
    stop = time.monotonic() + wait_seconds
    cards = {s: load(DATA / (s + ".json")) for s in ("small-silicon", "memory")}
    seen = {}
    keys = cards["small-silicon"] + cards["memory"]
    need(len(set(keys)) == len(keys))
    while True:
        for key in keys:
            if key in seen or not (home / (digest(key) + ".response")).exists():
                continue
            r = receipt.read_codex(home, key, tasks[key])
            need(r is not None)
            seen[key] = r
            print(key, r["status"], r.get("stage"), r.get("passed"), flush=True)
        if len(seen) == len(keys) or time.monotonic() >= stop:
            break
        time.sleep(5)
    for name, group in cards.items():
        save(dest / (name + "-checked.json"), [seen[k] for k in group if k in seen])
    return len(seen)


if __name__ == "__main__":
    import argparse

    a = argparse.ArgumentParser()
    a.add_argument("home", type=Path)
    a.add_argument("destination", type=Path)
    a.add_argument("--wait", type=int, default=0)
    x = a.parse_args()
    print(available(x.home, x.destination, x.wait))

"""Extended verification of stored CVDP submissions, never another generation."""

import argparse
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from v20 import native, panel
from v20.source import DATA, ROOT, bank, digest, load, need, nv, save, seal


def replay(home, out, jobs=2):
    cards = bank()
    nv()
    registry = {x["id"]: x for x in load(DATA / "catalog.json")}
    work = ROOT / "runs/external"
    pending = []
    for file in sorted((work / "grades/deepseek").glob("*.json")):
        g = load(file)
        if g["status"] != "timeout":
            continue
        checked = work / "recheck/deepseek" / file.name
        if checked.exists() and load(checked)["status"] == "verdict":
            continue
        need(file.stem == digest(g["id"]) and cards[g["id"]][0] == "code")
        pending.append(g)

    def one(g):
        k = g["id"]
        dest = out / (digest(k) + ".json")
        if dest.exists():
            return
        card = cards[k]
        q = load(home / (digest(g["source_id"]) + ".request"))
        r = load(home / (digest(g["source_id"]) + ".response"))
        need(
            r["ticket"] == seal(q) == g["receipt"]
            and g["answer"] == digest(r["text"])
            and g["response"] == seal(r)
        )
        need(
            g["harness"] == registry[k]["harness"]
            and q["prompt"] == digest(panel.question(card))
            and r["status"] == "ok"
        )
        start = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(
                dir="/private/tmp" if sys.platform == "darwin" else None
            ) as w:
                z = native.cvdp(
                    card, Path(w).resolve(), panel.answer(card, r["text"]), seconds=900
                )
        except native.Blocked as e:
            z = {"status": str(e)}
        details = z.pop("detail", None)
        if details:
            z["detail_hash"] = digest(details)
            if "TimeoutExpired" in details:
                z.update(status="timeout", passed=None)
        z.update(
            id=k,
            initial=seal(g),
            receipt=r["ticket"],
            answer=g["answer"],
            harness=g["harness"],
            limit=900,
            elapsed=round(time.monotonic() - start, 3),
        )
        save(dest, z)
        print(k, z["status"], z.get("passed"), z["elapsed"], flush=True)

    out.mkdir(exist_ok=True, parents=True)
    print("held submissions", len(pending), flush=True)
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(one, pending))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("home", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    replay(args.home, args.out)

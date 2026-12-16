"""Offline check of file locks, split sizes, prompt identity, bundled licenses and data statistics."""

import json

from assets import LOCK, OFFLINE, valid
from export import jobs, prompts, root
from pilot import build


def check():
    f = {d["path"]: d for x in LOCK for d in x["files"]}
    covered = set()
    for i in OFFLINE:
        covered.update(i.get("paths", [i.get("path")]))
    assert covered == set(f)
    assert len(f) == sum(len(x["files"]) for x in LOCK)
    iv = json.loads((root / "results/inventory.json").read_text())
    assert iv["volumes"] == len(OFFLINE) and iv["bytes"] == sum(
        x["size"] for x in f.values()
    )
    for n in ["gh/ve.tar.gz", "gh/rtl.tar.gz", "gh/he.tar.gz", "secom.zip"]:
        assert valid(root / "vendor" / n.split("/")[-1], f[n])
    assert build() == jobs("pilot")
    for s, n in [
        ("pilot", 48),
        ("dram72", 72),
        ("sample", 32),
        ("human164", 164),
        ("verilog155", 155),
    ]:
        q = [json.loads(l) for l in prompts(s).splitlines()]
        assert all(set(t) == {"id", "prompt"} for t in q)
        assert len(set(t["id"] for t in q)) == len(q) == n
    print(
        len(f),
        "locked objects;",
        len(LOCK),
        "sources;",
        len(OFFLINE),
        "volumes. Bundled data verified.",
    )


if __name__ == "__main__":
    check()

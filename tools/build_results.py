"""Regrade the published local sample. Run inside a disposable Linux worker."""

import argparse
import json
from pathlib import Path

from execute import assets
from export import root
from score import pairs, score
from weights import MODELS


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--isolated", action="store_true")
    p.add_argument("--dir", type=Path, default=root / "results/predictions")
    p.add_argument("--out", type=Path, default=root / "results/local.json")
    a = p.parse_args()
    if not a.isolated:
        p.error("use an offline worker and --isolated")
    res = []
    ext = assets()
    checksums = {m.lower() + "-q4_k_m": sha for m, rev, sha in MODELS}
    for folder, suite in [
        ("sample", "sample"),
        ("dram72", "dram72"),
        ("pilot", "pilot"),
        ("structured", "pilot"),
    ]:
        paths = sorted((a.dir / folder).glob("*.jsonl"))
        if {path.stem for path in paths} != set(checksums):
            raise ValueError("model set")
        for path in paths:
            run = score(suite, path, ext)
            m = run["meta"]
            if (
                m["model"] != path.stem
                or m["revision"] != checksums[path.stem]
                or run["flags"]
                or m["cap"] != (448 if suite == "sample" else 128)
                or m["protocol"]
                != ("chatml+json" if folder == "structured" else "chatml")
            ):
                raise ValueError("protocol drift")
            run["profile"] = folder
            res.append(run)
            print(
                folder,
                path.stem,
                {k: (s["passed"], s["n"]) for k, s in run["groups"].items()},
            )
    a.out.write_text(
        json.dumps(
            dict(version=1, runs=res, pairs=pairs(res)),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )


if __name__ == "__main__":
    main()

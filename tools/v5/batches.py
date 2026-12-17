"""Reconstruct the five public, prompt-only pilot sessions deterministically."""

import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

from . import lineage, timing

INSTRUCTION = (
    "Answer this evaluation independently. Work ONLY inside the assigned directory. "
    "Read tasks.json, a list of {id,prompt}. No external files, repository, other "
    "directories, network, tools other than local shell and Python standard library, or "
    "delegation. You may write a local solver. Write answers.json as a single JSON "
    "object mapping each opaque id to its requested answer object. Give your final "
    "number of submissions and any limitations, without asking for feedback."
)


def split():
    for prefix, module, count in [("T", timing, 3), ("F", lineage, 2)]:
        groups = defaultdict(list)
        for case in module.cases():
            groups[case["cluster"]].append(case)
        batches = [[] for _ in range(count)]
        rng = random.Random(20261217)
        offset = 0
        for group in groups.values():
            assert len(group) <= count
            rng.shuffle(group)
            for case in group:
                batches[offset % count].append(case)
                offset += 1
        for i, batch in enumerate(batches, 1):
            rng.shuffle(batch)
            tasks, keys = [], {}
            for c in batch:
                key = "%016x" % rng.getrandbits(64)
                tasks.append(dict(id=key, prompt=c["prompt"]))
                keys[key] = c["id"]
            yield (
                prefix + str(i),
                json.dumps(tasks, ensure_ascii=False, indent=2) + "\n",
                keys,
            )


def freeze(directory=None):
    manifest = {"instruction": INSTRUCTION, "batches": {}}
    for name, data, keys in split():
        if directory:
            path = Path(directory) / name
            path.mkdir(parents=True, exist_ok=False)
            (path / "tasks.json").write_text(data)
        manifest["batches"][name] = {
            "sha256": hashlib.sha256(data.encode()).hexdigest(),
            "ids": keys,
        }
    return manifest

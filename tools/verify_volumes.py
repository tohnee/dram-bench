"""Read-only offline recheck, using temporary space for one restored split object at a time."""

import argparse
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

from assets import LOCK, OFFLINE, restore, root, sha


def verify(folder, files, volumes):
    expected = {f["path"]: f for f in files}
    checked = set()
    seen = set()
    for v in volumes:
        path = folder / v["file"]
        if sha(path) != v["sha256"]:
            raise ValueError(v["file"])
        checked.add(path)
        if v["format"] == "zip":
            with zipfile.ZipFile(path) as z:
                for name in v["paths"]:
                    if name in seen:
                        raise ValueError("duplicate zip object " + name)
                    with z.open("vault/" + name) as fp:
                        h = hashlib.file_digest(fp, "sha256").hexdigest()
                    if h != expected[name]["sha256"]:
                        raise ValueError(name)
                    seen.add(name)
        print("OK", path.name, flush=True)
    for name in sorted(set(expected) - seen):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "object"
            restore(folder, target, expected[name], checked, volumes)
            if sha(target) != expected[name]["sha256"]:
                raise ValueError(name)
            print("OK", name, flush=True)
            seen.add(name)
    if len(seen) != len(files):
        raise ValueError("inventory mismatch")
    print("Verified", len(seen), "files in", len(volumes), "volumes")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--workload", action="store_true")
    a = p.parse_args()
    if a.workload:
        j = json.loads((root / "data/workload.json").read_text())
        verify(a.folder, j["files"], j["volumes"])
    else:
        verify(a.folder, [f for src in LOCK for f in src["files"]], OFFLINE)

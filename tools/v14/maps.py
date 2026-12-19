"""B111: public metadata cross-check and leakage diagnostics. No gated file access."""

import argparse
import zipfile
from collections import Counter, defaultdict

from v11.core import encode, output, read, require, sha
from v13.assets import source
from v13.mixed import group_key

from v14.inputs import V

REV = "b7c426a548caa976c89b9c7627473235c278a1e6"
SOURCE = (
    "https://huggingface.co/api/datasets/wafervqaanon/MixedWM38-VQA/revision/" + REV
)
NAMES = [
    "center",
    "donut",
    "edge_loc",
    "edge_ring",
    "loc",
    "near_full",
    "scratch",
    "random",
]


def paths(x):
    require(x["sha"] == REV and x["gated"] == "manual")
    files = sorted(
        f["rfilename"] for f in x["siblings"] if f["rfilename"].startswith("images/")
    )
    require(
        sha(encode(files))
        == "b246c0c640a3f75e556a1870ff980c3229b50b431a19b21ea316beaf9a03140d"
    )
    return files


def acquire():
    if not (V / "hf").exists():
        import requests

        r = requests.get(SOURCE, timeout=45)
        r.raise_for_status()
        paths(r.json())
        (V / "hf").write_bytes(r.content)
    paths(read(V / "hf"))


def target(x):
    import numpy as np

    # Which quadrant has most failing sites? Pure 90-degree rotations must rotate the answer.
    counts = [int((np.rot90(x, k)[:26, :26] == 2).sum()) for k in range(4)]
    high = max(counts)
    return counts.index(high) if counts.count(high) == 1 else -1


def replay(visitor=None):
    import numpy as np

    files = paths(read(V / "hf"))
    with (
        zipfile.ZipFile(source("wm.zip")) as z,
        z.open("Wafer_Map_Datasets.npz") as f,
        np.load(f, allow_pickle=False) as data,
    ):
        raw = data["arr_0"].astype("uint8")
        y = data["arr_1"]
    seen = set()
    by = Counter()
    agree = 0
    groups = defaultdict(set)
    for file in files:
        _, _level, label, n = file.split("/")
        j = int(n[-9:-4])
        require(j not in seen and 0 <= j < 38015)
        seen.add(j)
        names = [v for v, present in zip(NAMES, y[j], strict=True) if present]
        agree += int(("_".join(names) or "normal") == label)
        by[label] += 1
        if raw[j].max() < 3:
            groups[group_key(raw[j])].add(j)
    judged = Counter()
    for _, ids in sorted(groups.items()):
        if len({tuple(y[j]) for j in ids}) != 1:
            continue
        j = min(ids)
        if y[j].sum() < 2:
            continue
        tile = raw[j]
        t = target(tile)
        # Independent scan uses the (row, col) of failed sites only.
        a, b = np.where(tile == 2)
        counts = np.bincount(
            np.where(a < 26, b >= 26, 3 - (b >= 26)).astype(int), minlength=4
        )
        answer = (
            -1 if np.count_nonzero(counts == counts.max()) > 1 else int(counts.argmax())
        )
        require(
            answer == t and target(np.rot90(tile)) == (-1 if t < 0 else (t - 1) % 4)
        )
        if visitor is not None:
            visitor(tile, t)
        judged[str(t)] += 1
    return {
        "public_listing": len(seen),
        "directories": len(by),
        "matches_with_base_labels": agree,
        "base_local_Q": dict(judged),
        "rotation_checked": sum(judged.values()),
        "official_vqa_questions": 0,
        "revision": REV,
        "rankable": False,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--assets", action="store_true")
    if p.parse_args().assets:
        acquire()
    else:
        output(replay())

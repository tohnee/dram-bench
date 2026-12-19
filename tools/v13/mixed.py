"""MixedWM38 upstream maps (real + generated), not the manually gated VQA release."""

import argparse
import hashlib
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from v11.core import output, read, require

from v13.assets import source


def group_key(a):
    import numpy as np

    return min(
        hashlib.sha256(t.tobytes()).digest()
        for k in range(4)
        for t in (np.rot90(a, k), np.fliplr(np.rot90(a, k)))
    )


def score(labels, pred):
    require(
        len(pred) == len(labels) > 0
        and all(type(v) == int and 0 <= v < 256 for v in pred)
    )
    tp = sum((a & b).bit_count() for a, b in zip(labels, pred))
    total = sum(a.bit_count() + b.bit_count() for a, b in zip(labels, pred))
    groups = Counter(labels)
    hits = Counter(a for a, b in zip(labels, pred) if a == b)
    return {
        "exact": sum(hits.values()),
        "n": len(labels),
        "micro_f1": round(2 * tp / total, 7) if total else None,
        "macro_set_recall": round(
            sum(hits[a] / n for a, n in groups.items()) / len(groups), 7
        ),
        "by_pattern": {str(k): [hits[k], v] for k, v in sorted(groups.items())},
    }


def prepare():
    import numpy as np

    with (
        zipfile.ZipFile(source("wm.zip")) as z,
        z.open("Wafer_Map_Datasets.npz") as f,
        np.load(f, allow_pickle=False) as data,
    ):
        raw = data["arr_0"]
        y = data["arr_1"]
    require(
        raw.shape == (38015, 52, 52)
        and y.shape == (38015, 8)
        and y.min() == 0
        and y.max() == 1
    )
    require(raw.min() == 0 and raw.max() == 3)
    a = raw.astype("uint8")
    del raw
    codes = [int(c) for c in y @ (1 << np.arange(8))]
    bad = (a == 3).any(axis=(1, 2))
    groups = defaultdict(list)
    for i, img in enumerate(a):
        if not bad[i]:
            groups[group_key(img)].append(i)
    kept = []
    conflicts = 0
    extra = 0
    for key, ids in sorted(groups.items()):
        if len({codes[i] for i in ids}) != 1:
            conflicts += len(ids)
            continue
        kept.append(ids[0])
        extra += len(ids) - 1
    train = [i for i in kept if codes[i].bit_count() <= 1]
    test = [i for i in kept if codes[i].bit_count() >= 2]
    require(len(train) + len(test) + extra + conflicts + bad.sum() == len(a))

    def features(i):
        # 4x4 bins average absolute fault intensity, no wafer ID, row or lot order.
        return (a[i] == 2).reshape(13, 4, 13, 4).sum(axis=(1, 3)).ravel()

    x = np.asarray([features(i) for i in train], dtype=float)
    t = np.asarray([codes[i] for i in train])
    q = np.asarray([features(i) for i in test], dtype=float)
    audit = {
        "n": len(codes),
        "types": len(set(codes)),
        "bad_maps": int(bad.sum()),
        "invalid_pixels": int((a == 3).sum()),
        "conflicting_maps": conflicts,
        "duplicate_or_dihedral_extras": extra,
        "train": len(train),
        "test": len(test),
        "classes_train": len(set(t)),
        "classes_test": len({codes[i] for i in test}),
        "test_order": hashlib.sha256(
            b"".join(group_key(a[i]) for i in test)
        ).hexdigest(),
    }
    return audit, x, t, q, [codes[i] for i in test]


def predict(x, t, q):
    import numpy as np

    clean = x[t == 0].mean(axis=0)
    basis = np.stack([x[t == 1 << k].mean(axis=0) - clean for k in range(8)])
    # All 0..4-defect subsets allowed. Model gets neither test combinations nor counts.
    masks = [i for i in range(256) if i.bit_count() <= 4]
    probs = np.asarray([[m >> j & 1 for j in range(8)] for m in masks])
    centers = np.clip(clean + probs @ basis, 0, 16)
    d = ((centers**2).sum(axis=1) - 2 * q @ centers.T).round(6)
    return [masks[j] for j in d.argmin(axis=1)]


def replay(predictions=None, features=None):
    audit, x, t, q, y = prepare()
    if features is not None:
        with features.open("x") as f:
            import json

            json.dump(
                {
                    "train": x.astype(int).tolist(),
                    "labels": t.tolist(),
                    "test": q.astype(int).tolist(),
                    "order": audit["test_order"],
                },
                f,
            )
        return audit
    if predictions:
        p = read(predictions)
        require(p["order"] == audit["test_order"])
        return score(y, p["masks"])
    return {
        "audit": audit,
        "baseline": score(y, predict(x, t, q)),
        "vqa_original_tasks": 0,
        "mixed_real_and_synthetic": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    arg = parser.add_mutually_exclusive_group()
    arg.add_argument("--predictions", type=Path)
    arg.add_argument("--features", type=Path)
    args = parser.parse_args()
    output(replay(args.predictions, args.features))

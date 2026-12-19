"""B110. WaferSAGE source labels; no question, answers or filenames used as image features."""

import collections
import io
from statistics import mean

from v10.core import V, encode, output, require, sha, strict_pairs


def key(image):
    import numpy as np

    require(image.shape == (52, 52))
    return sha(
        min(np.rot90(a, k).tobytes() for a in (image, image[:, ::-1]) for k in range(4))
    )


def features(a):
    import numpy as np

    y, x = np.indices(a.shape, dtype=float) - 25.5
    r = np.hypot(x, y)
    theta = np.arctan2(y, x)
    # Both non-background levels, radial concentration and angular harmonics.
    result = []
    for t in (127, 255):
        b = a == t
        result.extend(
            [b.mean(), *(np.histogram(r[b], bins=np.linspace(0, 37, 12))[0] / 2704)]
        )
        result.extend(
            [abs(np.exp(1j * theta[b] * k).sum()) / 2704 for k in range(1, 7)]
        )
        for ax in (0, 1):
            result.append(b.mean(axis=ax).max())
    result[-2:] = sorted(result[-2:])
    result[18:20] = sorted(result[18:20])
    return result


def grade(y, p):
    vocab = set().union(*y)
    for _, v in strict_pairs(y, p):
        require(
            isinstance(v, (tuple, list))
            and len(v) == len(set(v)) > 0
            and set(v) <= vocab
        )
        require("Normal" not in v or len(v) == 1)
    exact = [set(t) == set(z) for t, z in zip(y, p)]
    groups = {}
    for label, criterion in [
        ("normal", lambda t: "Normal" in t),
        ("single", lambda t: len(t) == 1 and "Normal" not in t),
        ("compound", lambda t: len(t) > 1),
    ]:
        scores = [v for v, t in zip(exact, y) if criterion(t)]
        groups[label] = dict(
            n=len(scores), hits=sum(scores), rate=mean(scores) if scores else None
        )
    tp = den = 0
    per = {}
    for k in sorted(vocab - {"Normal"}):
        ok = sum(k in a and k in b for a, b in zip(y, p))
        count = sum((k in a) + (k in b) for a, b in zip(y, p))
        per[k] = 2 * ok / count
        tp += ok
        den += count
    return dict(
        n=len(y),
        exact=mean(exact),
        groups=groups,
        defect_micro_f1=(2 * tp / den if den else None),
        defect_macro_f1=mean(per.values()) if per else None,
        per_label_f1=per,
    )


def replay(export=False):
    import numpy as np
    import pyarrow.parquet as pq
    from PIL import Image

    observations = pq.read_table(
        V / "wafer.parquet", columns=["id", "record_id", "label", "image", "dimension"]
    ).to_pylist()
    record_groups = {}
    by = {}
    pool = collections.defaultdict(set)
    naive = collections.defaultdict(set)
    vectors = {}
    for o in observations:
        blob = o["image"]["bytes"]
        code = sha(blob)
        k = o["record_id"]
        labels = tuple(sorted(o["label"]))
        if code not in by:
            a = np.asarray(Image.open(io.BytesIO(blob)).convert("L"))
            group = key(a)
            vectors[group] = features(a)
            by[code] = group
        group = by[code]
        require(record_groups.setdefault(k, group) == group)
        pool[group].add(labels)
        naive[group].add(int(sha(o["id"].encode()), 16) % 5 == 0)
    require(len(observations) == 15253)
    good = sorted(k for k, v in pool.items() if len(v) == 1)
    train = [k for k in good if int(k, 16) % 5]
    test = [k for k in good if not int(k, 16) % 5]
    require(not set(train) & set(test))
    xx = np.asarray([vectors[k] for k in train])
    std = xx.std(axis=0).clip(0.0001)
    y = [next(iter(pool[k])) for k in test]
    if export:
        return dict(
            train=[[vectors[k], next(iter(pool[k]))] for k in train],
            query=[vectors[k] for k in test],
        ), y
    pred = []
    for k in test:
        d = (((xx - vectors[k]) / std) ** 2).sum(axis=1)
        votes = collections.Counter(
            next(iter(pool[train[i]])) for i in d.argsort(kind="stable")[:5]
        )
        pred.append(votes.most_common(1)[0][0])
    return dict(
        rows=len(observations),
        record_ids=len({o["record_id"] for o in observations}),
        dimensions=collections.Counter(o["dimension"] for o in observations),
        files=len(by),
        symmetry_groups=len(pool),
        quarantined=len(pool) - len(good),
        row_split_shared=sum(len(v) > 1 for v in naive.values()),
        training=len(train),
        held=len(test),
        held_pin=sha(encode(test)),
        controls=dict(
            normal=grade(y, [["Normal"]] * len(y)),
            knn5=grade(y, pred),
            oracle=grade(y, y),
        ),
    )


if __name__ == "__main__":
    output(replay())

"""B111, offline authorized exports only. Never use filenames as model input."""

import sys
from collections import Counter

from v6.seal import private, valid
from v7.custody import evidence
from v11.core import digest, encode, output, read, require, sha
from v13.mixed import score
from v14.maps import REV, V, paths

SPLITS = {"train": 7602, "val": 3800, "test": 26613}
MODES = ["stepwise_reasoning", "tuple_generation"]


def records(items, allowed, tuples=False):
    out = {}
    ids = set()
    for row in items:
        require(set(row) == {"id", "image", "conversations"} and type(row["id"]) == str)
        img = row["image"]
        key = row["id"].removesuffix("_multiq")
        require(
            img in allowed
            and img not in out
            and key
            and key not in ids
            and row["id"].endswith("_multiq") == tuples
        )
        c = row["conversations"]
        require(type(c) == list and c and all(v["value"].strip() for v in c))
        if c[0]["from"] == "system":
            c = c[1:]
        require(
            c
            and len(c) % 2 == 0
            and (not tuples or len(c) == 2)
            and "<image>" in c[0]["value"]
        )
        require(
            all(t["from"] == ("human" if not i % 2 else "gpt") for i, t in enumerate(c))
        )
        ids.add(key)
        out[img] = key
    return out


def verify(load, allowed, splits=SPLITS, nsmall=1900):
    joined = {}
    ids = set()
    for split, n in splits.items():
        a, b = [records(load(m, split), allowed, m == MODES[1]) for m in MODES]
        require(
            len(a) == n
            and a == b
            and not set(joined).intersection(a)
            and not ids.intersection(a.values())
        )
        ids.update(a.values())
        joined.update({k: (split, v) for k, v in a.items()})
    require(set(joined) == allowed)
    sample = records(load(MODES[1], "train_5pct"), allowed, True)
    require(
        len(sample) == nsmall
        and all(joined[k] == ("train", v) for k, v in sample.items())
    )
    return joined


def mask(bits):
    require(
        type(bits) == list
        and len(set(bits)) == len(bits)
        and all(type(i) == int and 0 <= i < 8 for i in bits)
    )
    return sum(1 << b for b in bits)


def grade(keys, review, decisions):
    # Curator projects shuffled Q2 options into the v14.maps.NAMES bit order using the taxonomy.
    require(set(review) == set(keys) == set(decisions) and len(keys) == len(set(keys)))
    return score([mask(review[k]) for k in keys], [mask(decisions[k]) for k in keys])


def audit(directory, pin, prediction_pin):
    root = private(directory)

    def verified(name, value):
        f = (root / name).resolve()
        require(f.is_relative_to(root) and valid(value) and digest(f) == value)
        return read(f)

    info = verified("authorization.json", pin)
    require(
        info["scope"] == "local-reviewed-Q2"
        and info["revision"] == REV
        and info["approved"] is True
    )
    checks = [
        evidence(root, info[k])
        for k in ("rights", "projection", "expert_a", "expert_b")
    ]
    require(len(set(checks)) == 4)

    def artifact(key):
        f = root / "annotations" / (key + ".json")
        return verified(f, info["pins"][key])

    allowed = set(paths(read(V / "hf")))
    joined = verify(lambda m, s: artifact(m + "/" + s), allowed)
    require(
        artifact("metadata/class_taxonomy") and artifact("metadata/eval_reference_pool")
    )
    # Use an opaque, unique prompt token mapped privately by curators. No scored model or dispatch here.
    by_id = read(root / info["projection"]["file"])
    expected = {i for s, i in joined.values() if s == "test"}
    require(by_id.keys() == expected)
    target = {}
    for k in expected:
        row = by_id[k]
        token = row["token"]
        require(
            valid(token)
            and token not in target
            and row["reviewed"] is True
            and row["a"] == row["b"]
        )
        target[token] = row["a"]
    result = grade(sorted(target), target, verified("predictions.json", prediction_pin))
    return {"local_Q2": result, "official_score": None, "redistribute": False}


def public():
    meta = read(V / "hf")
    p = paths(meta)
    entries = sorted(
        f["rfilename"]
        for f in meta["siblings"]
        if f["rfilename"].startswith("annotations/")
    )
    require(len(entries) == 9 and len(p) == sum(SPLITS.values()))
    return {
        "official_questions_run": 0,
        "verified_annotation_names": entries,
        "images_indexed": len(p),
        "access": "manual",
        "projection": "local Q2 only, unvalidated against gated export",
        "groups": dict(Counter(k.split("/")[1] for k in p)),
        "image_path_pin": sha(encode(p)),
    }


if __name__ == "__main__":
    output(audit(*sys.argv[1:]) if len(sys.argv) > 1 else public())

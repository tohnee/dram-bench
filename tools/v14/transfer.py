"""Secondary frozen product transfer. Reuse the three unmodified policies without new calls."""

import argparse
import io
import tarfile
from pathlib import Path

from v6.seal import private
from v11.core import digest, encode, output, read, require, sha

from v14 import inputs, panel, risk
from v14.inputs import D, R

NEW = {
    "EMR": "Intel-EMR/DDR/prefetch-on",
    "Grace": "NVIDIA-Grace/NEON_NATIVE",
    "EPYC": "CTE-AMD",
    "CLX": "Intel-CLX",
}
LOCK = D / "transfer.json"
VOTES = R / "transfer-votes.json"


def plan():
    return {
        "products": NEW,
        "primary": digest(R / "scores.json"),
        "plan": digest(panel.LOCK),
        "code": digest(Path(__file__)),
        "design": "Post-primary. Identical 9462 examples and high-load targets, 1 path per held-out product. Report by product even when empty. No refitting, no additional model calls.",
    }


def cases():
    panel.check()
    require(
        read(LOCK) == plan()
        and not set(NEW.values()).intersection(inputs.SETS.values())
    )
    primary, _ = inputs.curves()
    train = primary[0]["x"]["train"]
    items = []
    meta = {}
    with tarfile.open(inputs.TAR) as z:
        for k, p in NEW.items():
            (name,) = [
                n
                for n in z.getnames()
                if n.endswith("/Systems/HPC/" + p + "/processed/memory_curves.csv")
            ]
            g, meta[k] = inputs.histories(
                io.StringIO(z.extractfile(name).read().decode())
            )
            for i, (mix, a, hidden) in enumerate(g):
                limit = [3.5, 4.0, 4.5][i % 3]
                items.append(
                    {
                        "x": {"mix": mix, "known": a, "limit": limit, "train": train},
                        "group": k,
                        "y": [int(hidden > limit)],
                    }
                )
    require(
        not {sha(encode(t["x"])) for t in items}
        & {sha(encode(t["x"])) for t in primary}
    )
    return items, meta


def execute(root):
    require(not VOTES.exists())
    rows, _ = cases()
    result = {}
    for m, v in read(R / "scores.json")["models"].items():
        src = read(root / "calls" / ("curve-" + m + ".response"))["text"]
        require(sha(src.encode()) == v["curve"]["source"])
        result[m] = panel.predict(rows, src)
    return {
        "votes": result,
        "inputs": inputs.commit({"curve": rows}),
        "spec": digest(LOCK),
    }


def replay():
    rows, meta = cases()
    data = read(VOTES)
    require(
        data["inputs"] == inputs.commit({"curve": rows})
        and data["spec"] == digest(LOCK)
    )
    require(set(data["votes"]) == set(panel.MODELS))
    candidates = data["votes"] | {"rule": [risk.base("curve", r["x"]) for r in rows]}
    return {
        "products": meta,
        "secondary": True,
        "rankable": False,
        "models": {
            m: risk.metrics("curve", rows, pr) if pr is not None else None
            for m, pr in candidates.items()
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--evaluate")
    p.add_argument("--freeze", action="store_true")
    q = p.parse_args()
    output(
        plan() if q.freeze else execute(private(q.evaluate)) if q.evaluate else replay()
    )

"""Replay the open measurement task from original CMU data and published answer indices."""

import argparse
import tarfile
import tempfile
from pathlib import Path

from v6.seal import private
from v8 import blind
from v9.assets import check, fetch
from v10.assets import tree
from v11.core import digest, encode, output, read, require, sha

from v12.events import CMU, MODELS, R, bank, baseline, metric
from v12.panel import PLAN, executable


def acquire():
    item = next(o for o in read("data/v10/assets.json") if o["file"] == "voltage.tgz")
    archive = CMU.parents[1].with_suffix(".tgz")
    fetch(archive, item)
    check(archive, item)
    folder = archive.with_suffix("")
    if not folder.exists():
        with (
            tempfile.TemporaryDirectory(dir=folder.parent) as tmp,
            tarfile.open(archive) as f,
        ):
            f.extractall(tmp, filter="data")
            (src,) = Path(tmp).iterdir()
            require(not src.is_symlink() and tree(src) == item["tree"])
            src.rename(folder)
    require(tree(folder) == item["tree"])


def replay(calls=None):
    plan = read(PLAN)
    require(digest(CMU) == plan["public_measurements"])
    data = bank()
    spec = plan["tasks"]["bank"]
    require(
        sha(encode(data)) == spec["cases"]
        and [r["group"] for r in data] == spec["groups"]
    )
    require(
        [metric("bank", r["y"], baseline("bank", r["x"])) for r in data]
        == spec["control"]
    )
    report = read(R / "panel.json")
    predictions = read(R / "bank.json")["predictions"] if calls is None else {}
    for model in MODELS:
        record = report["models"][model]["bank"]
        if record["status"] != "ok":
            require(model not in predictions)
            continue
        if calls is not None:
            src = read(private(calls) / f"bank-{model}.response")["text"]
            require(sha(src.encode()) == record["source"])
            code = executable(src)
            values = []
            for row in data:
                run = blind.guest(code, [row["x"]])
                z = run["outputs"][0] if "outputs" in run else None
                values.append(z if metric("bank", row["y"], z) is not None else None)
            predictions[model] = values
        results = [
            metric("bank", r["y"], v)
            for r, v in zip(data, predictions[model], strict=True)
        ]
        require([v if v is not None else 0 for v in results] == record["points"])
    return {
        "predictions": predictions,
        "modules": len(data),
        "observed_vendors": sorted({r["group"] for r in data}),
        "training_sizes": [len(row["x"]["train"]) for row in data],
        "labels_hash": sha(encode([row["y"] for row in data])),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--fetch", action="store_true")
    group.add_argument("--extract", type=Path)
    opt = parser.parse_args()
    if opt.fetch:
        acquire()
    else:
        output(replay(opt.extract))

"""Fixed hash sample. Only upstream problem statements are sent to the model."""

import gzip
import hashlib
import json
import tarfile

from export import root


def samples(suite="sample"):
    if suite not in ("sample", "human164", "verilog155"):
        raise ValueError("unknown code suite")
    with tarfile.open(root / "vendor/he.tar.gz") as f:
        raw = gzip.decompress(
            f.extractfile(
                next(n for n in f.getnames() if n.endswith("HumanEval.jsonl.gz"))
            ).read()
        )
        py = [json.loads(s) for s in raw.splitlines()]
    with tarfile.open(root / "vendor/ve.tar.gz") as f:
        sv = [
            {
                "task_id": n.split("/")[-1][:-11],
                "prompt": f.extractfile(n).read().decode(),
            }
            for n in f.getnames()
            if "/dataset_spec-to-rtl/" in n
            and n.endswith("_prompt.txt")
            and "Prob099_" not in n
        ]
    assert len(py) == 164 and len(sv) == 155
    for group in {"sample": [py, sv], "human164": [py], "verilog155": [sv]}[suite]:
        for t in sorted(
            group,
            key=lambda z: hashlib.sha256(
                ("dram-bench-v1:" + z["task_id"]).encode()
            ).digest(),
        )[: 16 if suite == "sample" else None]:
            q = (
                "Complete this Python function. Output the full Python implementation without tests or explanation.\n"
                if group is py
                else "Write complete SystemVerilog code. Output only the module, no test or explanation.\n"
            )
            yield {"id": t["task_id"], "prompt": q + t["prompt"]}


if __name__ == "__main__":
    for s in samples():
        print(json.dumps(s, ensure_ascii=False))

"""Prepare non-executing workload manifests. No requests, no tool execution, no original answers in metadata mode."""

import argparse
import hashlib
import json
import random
from pathlib import Path

from assets import valid
from export import root


def digest(obj):
    b = json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(b).hexdigest(), len(b)


def turns(raw, sid, include=False):
    messages = json.loads(raw)
    if not isinstance(messages, list) or any(
        type(m) != dict or "role" not in m for m in messages
    ):
        raise ValueError("invalid trace")
    i = 0
    for at, m in enumerate(messages):
        if m["role"] != "assistant" or at == 0:
            continue
        i += 1
        prompt = messages[:at]
        key, size = digest(prompt)
        row = dict(
            kind="recorded_history",
            session=sid,
            turn=i,
            prompt_hash=key,
            input_json_bytes=size,
            reference_json_bytes=digest(m)[1],
        )
        if include:
            row["messages"] = prompt
        yield row


def synthetic(seed, n, size, prefix, include=False):
    rng = random.Random(seed)

    def words(k):
        return [f"w{rng.getrandbits(32):08x}" for _ in range(k)]

    shared = words(prefix)
    for i in range(n):
        seq = shared + words(size - prefix)
        messages = [dict(role="user", content=" ".join(seq))]
        key, count = digest(messages)
        row = dict(
            kind="synthetic",
            session=f"synthetic-{i}",
            turn=1,
            prompt_hash=key,
            input_json_bytes=count,
            words=size,
            shared_words=prefix,
        )
        if include:
            row["messages"] = messages
        yield row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["synthetic", "xml", "ticks", "tool"])
    p.add_argument("--vault", type=Path, default=root / "vault")
    p.add_argument("--limit", type=int, default=16, help="trajectory limit, not turns")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--words", type=int, default=256)
    p.add_argument("--shared", type=int, default=64)
    p.add_argument(
        "--include-messages",
        action="store_true",
        help="save prior turns locally; contains untrusted historical content",
    )
    a = p.parse_args()
    if not 0 <= a.shared <= a.words or a.limit < 1:
        p.error("invalid workload limits")
    if a.mode == "synthetic":
        for q in synthetic(a.seed, a.limit, a.words, a.shared, a.include_messages):
            print(json.dumps(q, ensure_ascii=False))
        return
    import pyarrow.parquet as pq

    spec = json.loads((root / "data/workload.json").read_text())
    remaining = a.limit
    for f in spec["files"]:
        if not f["path"].startswith("smith/data/" + a.mode + "-"):
            continue
        file = a.vault / f["path"]
        if not valid(file, f):
            raise ValueError("missing or changed " + f["path"])
        for batch in pq.ParquetFile(file).iter_batches(
            batch_size=8, columns=["traj_id", "messages"]
        ):
            for record in batch.to_pylist():
                for q in turns(
                    record["messages"], record["traj_id"], a.include_messages
                ):
                    print(json.dumps(q, ensure_ascii=False))
                remaining -= 1
                if remaining == 0:
                    return
    if remaining:
        raise SystemExit(f"requested {a.limit}, missing {remaining} trajectories")


if __name__ == "__main__":
    main()

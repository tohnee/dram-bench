"""GGUF inference only. This module never sees answer keys."""

import argparse
import hashlib
import json
import platform
import time
from pathlib import Path

import llama_cpp

p = argparse.ArgumentParser()
p.add_argument("prompts", type=Path)
p.add_argument("weights", type=Path, nargs="+")
p.add_argument("--out", type=Path, required=True)
p.add_argument("--limit", type=int, default=128)
p.add_argument("--threads", type=int, default=6)
p.add_argument(
    "--json",
    action="store_true",
    help="Constrain the answer object for diagnostic runs",
)
args = p.parse_args()
options = (
    {
        "response_format": {
            "type": "json_object",
            "schema": {
                "type": "object",
                "properties": {
                    "answer": {"anyOf": [{"type": "number"}, {"type": "string"}]}
                },
                "required": ["answer"],
                "additionalProperties": False,
            },
        }
    }
    if args.json
    else {}
)
items = [json.loads(l) for l in args.prompts.read_text().splitlines()]
assert items and all(set(t) == {"id", "prompt"} for t in items)
args.out.mkdir(parents=True, exist_ok=True)
for file in args.weights:
    with file.open("rb") as fp:
        sha = hashlib.file_digest(fp, "sha256").hexdigest()
    model = llama_cpp.Llama(
        model_path=str(file),
        verbose=False,
        n_ctx=4096,
        n_batch=512,
        n_threads=args.threads,
        n_threads_batch=args.threads,
        seed=42,
        chat_format="chatml",
    )
    dest = args.out / (file.stem + ".jsonl")
    metadata = dict(
        model=file.stem,
        revision=sha,
        engine="llama-cpp-python " + llama_cpp.__version__,
        platform=platform.machine(),
        threads=args.threads,
        cap=args.limit,
        protocol="chatml+json" if args.json else "chatml",
        temperature=0,
        seed=42,
        ctx=4096,
        source="local",
        dataset_hash=hashlib.sha256(args.prompts.read_bytes()).hexdigest(),
    )
    with dest.open("x", encoding="utf8") as out:
        for i, t in enumerate(items):
            tic = time.monotonic()
            r = model.create_chat_completion(
                messages=[dict(role="user", content=t["prompt"])],
                temperature=0,
                max_tokens=args.limit,
                seed=42,
                **options,
            )
            latency = round(time.monotonic() - tic, 4)
            c = r["choices"][0]
            row = dict(
                id=t["id"],
                meta=metadata,
                output=c["message"]["content"],
                finish=c["finish_reason"],
                seconds=latency,
                usage=r["usage"],
                cost_usd=None,
            )
            print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
            if i % 12 == 0:
                print(file.stem, i + 1, len(items), latency, flush=True)
    model.close()

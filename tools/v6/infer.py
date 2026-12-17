"""Standalone one-token constrained A/B evaluation. No scorer or keys."""

import hashlib, json, sys, time
from pathlib import Path
import llama_cpp


def infer(file, model, out):
    start = time.monotonic()
    m = llama_cpp.Llama(
        model_path=str(model),
        verbose=False,
        n_ctx=512,
        n_batch=512,
        n_threads=5,
        n_threads_batch=5,
        seed=42,
        chat_format="chatml",
    )
    if [m.detokenize([i]) for i in [32, 33]] != [b"A", b"B"]:
        raise ValueError("wrong tokenizer")
    data = json.loads(file.read_bytes())
    with model.open("rb") as f:
        weight = hashlib.file_digest(f, "sha256").hexdigest()
    meta = dict(
        engine=llama_cpp.__version__,
        model=model.name,
        weights=weight,
        cap=1,
        threads=5,
        ctx=512,
        seed=42,
        mode="ChatML A/B next-token argmax",
        input_sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
    )
    with out.open("x") as f:
        print(json.dumps(meta), file=f, flush=True)
        for r in data:
            if set(r) != {"id", "prompt"}:
                raise ValueError("prompt-only file required")
            msg = (
                "<|im_start|>user\n"
                + r["prompt"]
                + "<|im_end|>\n<|im_start|>assistant\n"
            )
            ts = m.tokenize(msg.encode(), add_bos=False, special=True)
            if len(ts) > 511:
                raise ValueError("overflow")
            m.reset()
            m.eval(ts)
            a, b = m._ctx.get_logits_ith(-1)[32:34]
            if not -500 < a - b < 500 or a == b == 0:
                raise ValueError("invalid logits")
            print(
                json.dumps(
                    dict(
                        id=r["id"],
                        n=len(ts),
                        choice="A" if a >= b else "B",
                        margin=round(a - b, 6),
                    )
                ),
                file=f,
                flush=True,
            )
    print(model.name, len(data), round(time.monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    base = Path(sys.argv[1])
    for p in sorted(Path("weights").glob("*.gguf")):
        infer(base / "prompts.json", p, base / (p.stem + ".jsonl"))

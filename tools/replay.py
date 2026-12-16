"""Replay saved first attempts. No inference, provider SDK or credentials needed."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from box import preflight
from execute import assets
from export import jobs, prompts, root
from score import score

DIR = root / "results/v2"
PANELS = {
    "pilot": ["A1"],
    "dram72": ["A2"],
    "sample": ["B1"],
    "repair14": ["C1"],
    "semi320": ["D1", "E1"],
    "layout158": ["F1"],
    "fab16": ["G1"],
    "rtllm39": ["H1", "I1"],
}


def ingest(suite, source):
    expected = {r["id"]: r["prompt"] for r in jobs(suite)}
    got = {}
    for panel in PANELS[suite]:
        d = source / panel[0]
        items = [json.loads(s) for s in (d / ("q" + panel[1])).read_text().splitlines()]
        text = (d / ("a" + panel[1])).read_text()
        if panel[0] in "ABCHI":
            if panel[0] in "BHI":
                blocks = re.split(r"(?m)^@@ (.+?)\n", text)
                assert not blocks[0]
                values = dict(
                    zip(
                        blocks[1::2],
                        (x.rstrip("\n") for x in blocks[2::2]),
                        strict=True,
                    )
                )
                assert len(values) == len(blocks) // 2
            else:
                values = dict(
                    zip([t["id"] for t in items], text.splitlines(), strict=True)
                )
        else:
            values = dict(s.split(" ", 1) for s in text.splitlines())
            assert len(values) == len(text.splitlines())
        assert set(values) == {t["id"] for t in items}
        for item in items:
            k = item["id"]
            assert k not in got and expected[k] == item["prompt"], k
            got[k] = dict(id=k, batch=panel, output=values[k])
    assert set(got) == set(expected)
    out = DIR / "answers" / (suite + ".jsonl")
    out.parent.mkdir(exist_ok=True)
    with out.open("x") as fp:
        for k in expected:
            print(json.dumps(got[k], ensure_ascii=False), file=fp)


def replay(suite):
    import tempfile

    meta = dict(
        source="blind-batch",
        model="gpt-6.3-astra",
        label="GPT-6.3 Astra Max",
        revision="unreported",
        engine="independent conversation",
        protocol="blind-batch-v1",
        options=dict(reasoning_effort="max"),
        cap=None,
        dataset_hash=hashlib.sha256(prompts(suite).encode()).hexdigest(),
    )
    src = DIR / "answers" / (suite + ".jsonl")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "records"
        with p.open("w") as fp:
            for ans in map(json.loads, src.read_text().splitlines()):
                print(
                    json.dumps(
                        dict(**ans, meta=meta, finish="end_turn"), ensure_ascii=False
                    ),
                    file=fp,
                )
        data = score(suite, p, assets() if suite == "sample" else None, boxed=True)
        data["answer_sha256"] = hashlib.sha256(src.read_bytes()).hexdigest()
        return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--ingest", type=Path, help="one-time normalization of blind panel files"
    )
    parser.add_argument("--only", choices=list(PANELS), nargs="+")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    print(preflight(), file=sys.stderr)
    for suite in args.only or PANELS:
        if args.ingest:
            ingest(suite, args.ingest)
        result = replay(suite)
        dest = DIR / (suite + ".json")
        if args.save:
            dest.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
        elif result != json.loads(dest.read_text()):
            raise RuntimeError("replay changed " + suite)
        print(
            suite,
            {
                k: (v["passed"], v["n"], v["failures"])
                for k, v in result["groups"].items()
            },
            flush=True,
        )


if __name__ == "__main__":
    main()

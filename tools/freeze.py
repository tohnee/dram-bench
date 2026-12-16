"""Materialize clean question-only files and verify every published row and first attempt."""

import argparse
import hashlib
import json

from export import jobs, prompts, root
from replay import PANELS


def lines(rows):
    return "".join(
        json.dumps({k: t[k] for k in ("id", "prompt")}, ensure_ascii=False) + "\n"
        for t in rows
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true")
    p.add_argument("--check-bases", action="store_true")
    args = p.parse_args()
    folder = root / "data/v2/questions"
    if args.write:
        folder.mkdir(parents=True, exist_ok=True)

    def check(name, s):
        path = folder / name
        if args.write:
            path.write_text(s)
        if path.read_text() != s:
            raise RuntimeError("materialized question mismatch " + name)

    rows = jobs("semi3899")
    assert len(rows) == 3899 == len({r["prompt"] for r in rows})
    for g in range(1, 17):
        name = f"S{g:02}"
        check(name + ".jsonl", lines(t for t in rows if t["id"].startswith(name + "-")))
    for suite in ["fab16", "layout158"]:
        check(suite + ".jsonl", prompts(suite))
    results = root / "results/v2"
    overall = json.loads((results / "max.json").read_text())
    n = 0
    for suite in PANELS:
        data = json.loads((results / (suite + ".json")).read_text())
        ans = results / "answers" / (suite + ".jsonl")
        text = (
            prompts(suite)
            if suite != "repair14" or args.check_bases
            else (folder.parent / "repair-prompts.jsonl").read_text()
        )
        assert hashlib.sha256(ans.read_bytes()).hexdigest() == data["answer_sha256"]
        assert hashlib.sha256(text.encode()).hexdigest() == data["meta"]["dataset_hash"]
        ids = [json.loads(l)["id"] for l in text.splitlines()]
        assert (
            ids
            == [json.loads(l)["id"] for l in ans.read_text().splitlines()]
            == [t["id"] for t in data["items"]]
        )
        assert len(ids) == len(set(ids))
        for k, v in data["groups"].items():
            rows = [t for t in data["items"] if t["track"] == k]
            (summary,) = [
                t for t in overall["scores"] if t["suite"] == suite and t["track"] == k
            ]
            assert len(rows) == v["n"] == summary["tasks"]
            assert (
                sum(r["state"] == "pass" for r in rows)
                == v["passed"]
                == summary["passed"]
            )
            assert [r["id"] for r in rows if r["state"] != "pass"] == summary[
                "failures"
            ]
        n += len(ids)
    assert n == overall["total_answers"]
    print("Verified questions, answer hashes and", n, "graded items")


if __name__ == "__main__":
    main()

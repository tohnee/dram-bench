"""Scoring API. No model calls, no private input export, no cross-fold sharing of a QuickJS context."""

import argparse
from pathlib import Path

from v6.seal import private

from v10 import cases, fab, pilot, wafer
from v10.core import D, encode, output, read, require, sha


def bundle(k):
    if k == "fab":
        docs, items = fab.prepare()
        return dict(corpus=docs, questions=[r[2] for r in items]), lambda p: fab.grade(
            docs, items, p
        )
    if k == "wafer":
        x, y = wafer.replay(export=True)
        return x, lambda p: wafer.grade(y, p)
    require(k == "cases")
    rows = read(D / "cases.json")
    return cases.views(rows), lambda p: cases.score(rows, p)


def solve(k, src, root=None):
    if k == "isolate":
        require(root is not None)
    module = pilot.TASKS[k]
    x, y, _ = pilot.prepare(k, private(root) if root else None)
    lock = read(pilot.PLAN)["tasks"][k]
    require(
        lock["input_hash"] == sha(encode(x)) and lock["label_hash"] == sha(encode(y))
    )
    answer = pilot.run(src, x)
    require(answer == pilot.run(src, x))
    return dict(
        task=k,
        source_hash=sha(src.encode()),
        metrics=module.score(y, answer),
        rankable=False,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task", choices=(*pilot.TASKS, "cases", "fab", "wafer"))
    ap.add_argument("action", choices=("prompt", "score", "export"))
    ap.add_argument("submission", type=Path, nargs="?")
    ap.add_argument("--private", type=Path)
    ap.add_argument("--stage", type=int, choices=(1, 2))
    a = ap.parse_args()
    if a.task in pilot.TASKS:
        if a.action == "prompt":
            return print(pilot.HEADER + pilot.PROMPT[a.task])
        require(a.action == "score" and a.submission is not None)
        return output(solve(a.task, a.submission.read_text(), a.private))
    x, grade = bundle(a.task)
    if a.action == "export":
        if a.task == "cases":
            require(a.stage is not None)
            x = x[a.stage - 1]
        return output(x)
    require(a.action == "score" and a.submission is not None)
    output(grade(read(a.submission)))


if __name__ == "__main__":
    main()

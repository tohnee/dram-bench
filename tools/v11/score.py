"""Offline scoring for frozen public calibration. Does not call any provider."""

import argparse
from pathlib import Path
from v11.core import encode, sha, digest, read, require, output
from v11.pilot import TASKS, PLAN, PROMPT, HEADER, prepare, run


def verified(k):
    spec = read(PLAN)["tasks"][k]
    x, y, c = prepare(k, None)
    require(
        sha(encode(x)) == spec["input_hash"] and sha(encode(y)) == spec["label_hash"]
    )
    require(
        len(x) == spec["batches"]
        and digest(Path(TASKS[k].__file__)) == spec["module_hash"]
    )
    return x, y


def score(k, submission, js=False):
    x, y = verified(k)
    if js:
        code = submission.read_text()
        predictions = run(code, x)
        require(encode(predictions) == encode(run(code, x)))
    else:
        predictions = read(submission)
    return dict(
        task=k,
        plan=digest(PLAN),
        sha256=digest(submission),
        metrics=TASKS[k].score(y, predictions),
        rankable=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=TASKS)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prompt", action="store_true")
    group.add_argument("--js", type=Path)
    group.add_argument("--predictions", type=Path)
    args = parser.parse_args()
    if args.prompt:
        print(HEADER + PROMPT[args.task])
    else:
        output(score(args.task, args.js or args.predictions, args.js is not None))

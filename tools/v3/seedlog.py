"""Retain actual seed IDs before the pinned upstream runner deletes its temporary log.

This wrapper instruments one exact upstream version. It does not infer seed IDs
from task order or alter pass/fail logic. Candidate reports stay on the evaluator.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

RUNNER_SHA256 = "796d561b5bfcae6d61018282b38d8fd733c3447431282603aa590502b76ab29b"
READ_REWARD = "res = json.loads(reward_json.read_text(encoding='utf-8'))"


def capture(report, task, log_dir, output):
    if report["task_id"] != task or not re.fullmatch(r"case_[0-9]+", task):
        raise ValueError("wrong task log")
    paths = sorted(log_dir.glob("result_seed_*.json"))
    rows = report.get("seed_results", [])
    if len(rows) != len(paths):
        raise ValueError("incomplete raw seed log")
    dest = output / task
    dest.mkdir(parents=True, exist_ok=False)
    for path, row in zip(paths, rows):
        match = re.fullmatch(r"result_seed_([0-9]+)\.json", path.name)
        if not match or path.is_symlink() or not path.is_file():
            raise ValueError("invalid seed log filename")
        seed = int(match.group(1))
        data = path.read_bytes()
        if json.loads(data) != row or ("seed" in row and row["seed"] != seed):
            raise ValueError("seed log does not match native report")
        (dest / path.name).write_bytes(data)
        row["seed"] = seed
        row["artifact_sha256"] = hashlib.sha256(data).hexdigest()


def instrument(script):
    # Pin the hook to the reviewed location. Reject any upstream drift.
    if hashlib.sha256(script).hexdigest() != RUNNER_SHA256:
        raise ValueError("unreviewed SiliconBench runner")
    source = script.decode()
    if source.count(READ_REWARD) != 1:
        raise ValueError("missing or ambiguous capture point")
    return source.replace(
        READ_REWARD,
        READ_REWARD + "\n                _save_seeds(res, task_id, log_dir)",
    )


if __name__ == "__main__":
    path = Path("/suite/scripts/run_harbor_eval.py")
    output = Path(sys.argv[sys.argv.index("--output") + 1]).parent / "seeds"
    program = compile(instrument(path.read_bytes()), str(path), "exec")

    def save_seeds(report, task, logs):
        capture(report, task, logs, output)

    exec(
        program,
        {"__name__": "__main__", "__file__": str(path), "_save_seeds": save_seeds},
    )

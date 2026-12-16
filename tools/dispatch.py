"""V2 scores are worker-only where the outputs are executable."""

import json
import os
import re
import subprocess
from pathlib import Path

import box
from export import root


def basic(task, record):
    try:
        r = box.run(
            ["python3", "-S", "/worker/tools/worker.py"],
            stdin=json.dumps([task, record]),
            timeout=18,
            leaf=False,
            mounts=[(root / "tools", "/worker/tools")],
        )
    except subprocess.TimeoutExpired:
        return "timeout"
    if r.returncode:
        raise RuntimeError(r.stderr[-900:])
    return json.loads(r.stdout)


def v2(task, r, suite, external):
    if not r:
        return "missing"
    if r.get("error"):
        return "service_error"
    if r["finish"] not in ("completed", "stop", "end_turn", "STOP", "stop_sequence"):
        return (
            "truncated"
            if r["finish"]
            in ("length", "max_tokens", "incomplete", "MAX_TOKENS", "max_output_tokens")
            else "nonstop"
        )
    answer = r.get("output", "").strip()
    if not answer:
        return "empty"
    if suite.startswith("semi"):
        if not re.fullmatch("[ABCD]", answer):
            return "format"
        return "pass" if answer == task["gold"] else "wrong"
    if suite == "rtllm39":
        import rtllm

        return rtllm.execute(rtllm.raw()[task["id"]], answer)
    if suite == "fab16":
        from fab import check

        result = check(task, answer)
    elif suite == "layout158":
        from layout import check

        result = check(task, answer)
    elif suite == "repair14":
        from repairs import test

        result = test(
            external["cases"][task["id"]],
            Path(os.environ.get("BENCH_VAULT", root / "vault/v2")),
            answer=answer,
        )
    else:
        raise ValueError(suite)
    external["logs"][task["id"]] = result
    return result["state"]


def prepare(suite):
    result = {"logs": {}}
    if suite == "repair14":
        from repairs import PANEL

        result["cases"] = {t["id"]: t for t in json.loads(PANEL.read_text())}
    return result

"""Subscription-only single-response testing. No purchases, fallback models, or paid API clients."""

import itertools
import json
import os
import signal
import subprocess
import tempfile
import time

from v6.seal import encode, require, sha
from v7.panel import WIRES, holm, paired

MODEL = "gpt-6.3-astra"
BUDGET = {"turns": 1, "seconds": 240, "tokens": 64000, "tools": 0, "extra_spend": 0}
OFF = [
    "hooks",
    "shell_tool",
    "unified_exec",
    "shell_snapshot",
    "apps",
    "plugins",
    "memories",
    "multi_agent",
    "multi_agent_v2",
    "image_generation",
    "browser_use_external",
]
INSTRUCTION = "You are implementing one small JavaScript function. Use no tools. Reply with function source only, without preamble or analysis."


def covered(info):
    if info.get("ordinaryUsageAllowed") is not True:
        return False
    q = info["rateLimits"]
    if q.get("planType") not in ("plus", "pro", "prolite"):
        return False
    credits = q.get("credits")
    if (
        not credits
        or credits.get("hasCredits") is not False
        or credits.get("unlimited")
    ):
        return False
    checks = [q.get("primary")]
    if q.get("secondary"):
        checks.append(q["secondary"])
    return all(
        s and type(s.get("usedPercent")) == int and 0 <= s["usedPercent"] < 80
        for s in checks
    )


def environment():
    return {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "HOME",
            "PATH",
            "LANG",
            "USER",
            "TMPDIR",
            "HTTPS_PROXY",
            "https_proxy",
            "http_proxy",
            "HTTP_PROXY",
            "SSL_CERT_FILE",
            "NO_PROXY",
            "no_proxy",
        )
    }


def quota():
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {
                    "name": "dram_bench",
                    "title": "DRAM",
                    "version": "0.8.0",
                },
                "capabilities": {"experimentalApi": True},
            },
        },
        {"method": "initialized", "params": {}},
        {"id": 2, "method": "account/rateLimits/read", "params": {}},
        {"id": 3, "method": "model/list", "params": {}},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        p = subprocess.Popen(
            ["codex", "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=environment(),
            cwd=tmp,
        )
        try:
            import selectors

            sel = selectors.DefaultSelector()
            sel.register(p.stdout, selectors.EVENT_READ)
            cache = b""
            responses = {}
            for msg in messages:
                p.stdin.write(encode(msg) + b"\n")
                p.stdin.flush()
                if "id" not in msg:
                    continue
                deadline = time.monotonic() + 35
                while msg["id"] not in responses:
                    require(time.monotonic() < deadline)
                    if b"\n" not in cache:
                        require(sel.select(timeout=15))
                        block = os.read(p.stdout.fileno(), 65536)
                        require(block)
                        cache += block
                        continue
                    line, cache = cache.split(b"\n", 1)
                    x = json.loads(line)
                    if "result" in x:
                        responses[x["id"]] = x["result"]
            state = responses[2]
            models = [r["id"] for r in responses[3]["data"]]
            require(MODEL in models and covered(state))
            q = state["rateLimits"]
            return {
                "model_available": MODEL,
                "ordinaryUsageAllowed": True,
                "rateLimits": {
                    k: q[k] for k in ("primary", "secondary", "planType", "credits")
                },
            }
        finally:
            sel.close()
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdout.close()
            p.stdin.close()


def parse(rows):
    require(
        [r["type"] for r in rows if r["type"] not in ("item.completed", "item.started")]
        == ["thread.started", "turn.started", "turn.completed"]
    )
    require(
        all(
            r["item"]["type"] in ("agent_message", "reasoning")
            for r in rows
            if r["type"].startswith("item.")
        )
    )
    texts = [
        r["item"]["text"]
        for r in rows
        if r["type"] == "item.completed" and r["item"]["type"] == "agent_message"
    ]
    require(len(texts) == 1)
    u = rows[-1]["usage"]
    require(
        all(type(u[k]) == int and u[k] >= 0 for k in ("input_tokens", "output_tokens"))
    )
    return {
        "text": texts[0],
        "tokens": u["input_tokens"] + u["output_tokens"],
        "usage": u,
    }


def call(prompt):
    cmd = [
        "codex",
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--json",
        "-m",
        MODEL,
    ]
    for feature in OFF:
        cmd += ["--disable", feature]
    for kv in [
        'model_reasoning_effort="medium"',
        'web_search="disabled"',
        "project_doc_max_bytes=0",
        "mcp_servers={}",
        "developer_instructions=" + json.dumps(INSTRUCTION),
    ]:
        cmd += ["-c", kv]
    cmd += ["-"]
    with tempfile.TemporaryDirectory() as tmp:
        start = time.monotonic()
        p = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=environment(),
            cwd=tmp,
            start_new_session=True,
        )
        try:
            out, err = p.communicate(prompt.encode(), timeout=BUDGET["seconds"])
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            return {"status": "timeout", "seconds": time.monotonic() - start}
        seconds = time.monotonic() - start
    result = {
        "seconds": seconds,
        "exit": p.returncode,
        "response_sha256": sha(out),
        "stderr_sha256": sha(err),
    }
    try:
        rows = [json.loads(s) for s in out.splitlines()]
        result["events"] = [x.get("type") for x in rows]
        require(p.returncode == 0)
        result.update(parse(rows))
        result["status"] = (
            "ok"
            if result["tokens"] <= BUDGET["tokens"] and seconds <= BUDGET["seconds"]
            else "over_budget"
        )
    except (ValueError, KeyError, TypeError, IndexError):
        result["status"] = "invalid_session"
    return result


def summarize(tasks, records):
    require(tasks and records.keys() <= WIRES.keys())
    by = {}
    complete = []
    for name in WIRES:
        answers = records.get(name, {})
        require(
            answers.keys() <= tasks.keys()
            and all(type(x["delivered"]) == bool for x in answers.values())
        )
        n = len(answers)
        by[name] = {
            "planned": len(tasks),
            "attempted": n,
            "missing": len(tasks) - n,
            "passed": sum(x["delivered"] for x in answers.values()) if n else None,
        }
        if n == len(tasks):
            complete.append(name)
    pairs = []
    for a, b in itertools.combinations(complete, 2):
        ds = [records[a][i]["delivered"] - records[b][i]["delivered"] for i in tasks]
        # Sensitivity: group all potentially related mechanisms in one track together.
        pairs.append(dict(a=a, b=b, **paired(ds, list(tasks.values()))))
    for r, p in zip(pairs, holm([v["p"] for v in pairs])):
        r["holm"] = p
    return {
        "by_provider": by,
        "pairs": pairs,
        "rankable": False,
        "enterprise_acceptance": "pending",
    }

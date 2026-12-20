"""Explicit paid opt-in, fixed origins. Do not persist chain of thought or credentials."""

import argparse
import concurrent.futures as cf
import http.client
import json
import os
import re
import threading
import time
from pathlib import Path

from v8 import trial
from v20.source import digest, load, need, save, seal, unique

from .plan import (
    API_LIMIT,
    DATA,
    PLAN,
    SETTINGS,
    SLOTS,
    SYSTEM,
    extended,
    freeze,
    packets,
    specialist,
    timed_groups,
)

HOSTS = {"deepseek": "api.deepseek.com", "kimi": "api.moonshot.cn"}
WIRE = {"deepseek": "deepseek-flash", "kimi": "kimi-k3.1-pro"}


def credential(slot):
    if slot == "deepseek":
        return os.environ["DEEPSEEK_API_KEY"]
    return (
        os.environ.get("MOONSHOT_API_KEY")
        or load(Path.home() / ".local/share/opencode/auth.json")["moonshotai-cn"]["key"]
    )


def body(slot, question, limit=API_LIMIT):
    data = {
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": question},
        ],
        "model": WIRE[slot],
        "max_tokens": limit,
        "stream": False,
    }
    if slot == "deepseek":
        data["reasoning_effort"] = "high"
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def extract(slot, x):
    model = x["model"]
    need(
        model == WIRE[slot]
        or (slot == "deepseek" and re.fullmatch(r"deepseek-v4\.1-flash(-\d+)?", model))
    )
    (c,) = x["choices"]
    m = c["message"]
    need(m["role"] == "assistant" and not m.get("tool_calls"))
    answer = m.get("content") or ""
    need(type(answer) == str)
    u = x["usage"]
    usage = {k: u[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
    need(
        all(type(v) == int and v >= 0 for v in usage.values())
        and 0 < u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
    )
    reasoning = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if reasoning is not None:
        need(type(reasoning) == int and 0 <= reasoning <= u["completion_tokens"])
        usage["reasoning_tokens"] = reasoning
    return {
        "reply_model": model,
        "session": digest(x["id"]),
        "text": answer,
        "tokens": u["total_tokens"],
        "usage": usage,
        "finish": c["finish_reason"],
        "status": (
            "ok" if c["finish_reason"] == "stop" and answer.strip() else "incomplete"
        ),
    }


def post(slot, payload, key, seconds=SETTINGS["seconds"]):
    conn = http.client.HTTPSConnection(HOSTS[slot], timeout=seconds)
    started = time.monotonic()
    row = {}

    def close_socket():
        import socket

        if conn.sock:
            try:
                conn.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    timer = threading.Timer(seconds, close_socket)
    timer.start()
    try:
        conn.request(
            "POST",
            "/v1/chat/completions",
            payload,
            {"Content-Type": "application/json", "Authorization": "Bearer " + key},
        )
        r = conn.getresponse()
        row["http"] = r.status
        raw = r.read()
        row["response_sha256"] = digest(raw)
        if r.status != 200:
            row["status"] = (
                "rejected"
                if r.status in (400, 401, 402, 403, 404, 422, 429)
                else "transport"
            )
            try:
                err = json.loads(raw)["error"]
                code = str(err.get("code") or err.get("type"))
                row["error"] = (
                    code
                    if re.fullmatch(r"[\w.-]{1,60}", code) and key not in code
                    else "unknown"
                )
            except (ValueError, KeyError, TypeError, AttributeError):
                pass
        else:
            result = extract(slot, json.loads(raw, object_pairs_hook=unique))
            need(key not in result["text"])
            row.update(result)
    except (
        ValueError,
        OSError,
        http.client.HTTPException,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
    ) as exc:
        row.update(status="transport", error=type(exc).__name__)
    finally:
        timer.cancel()
        conn.close()
    row["seconds"] = round(time.monotonic() - started, 4)
    if row["seconds"] > seconds:
        row["status"] = "timeout"
    elif row.get("tokens", 0) > SETTINGS["tokens"]:
        row["status"] = "over_budget"
    return row


def dispatch(slot, path, job, msg, policy, quota=None, limit=API_LIMIT):
    payload = None if slot == "astra" else body(slot, msg, limit)
    key = None if slot == "astra" else credential(slot)
    need(slot == "astra" or (type(key) == str and bool(key.strip())))
    # Previously rejected requests were never generated. A resumed process may
    # have more than ten such receipts. Do not sleep again for past refusals.
    prior = len(list(path.glob(job + ".*.request")))
    for i in range(prior + 4):
        base = path / f"{job}.{i:02}"
        ticket = Path(str(base) + ".request")
        reply = Path(str(base) + ".response")
        info = {
            "job": job,
            "slot": slot,
            "model": SLOTS[slot],
            "system": digest(SYSTEM),
            "prompt": digest(msg),
            "protocol": seal(policy),
            "payload": digest(payload) if payload else None,
        }
        if i < prior:
            need(ticket.exists(), "gap in prior requests")
        if ticket.exists():
            q = load(ticket)
            need(
                all(q[k] == v for k, v in info.items()) and reply.is_file(),
                "conflict or interrupted call",
            )
            r = load(reply)
            need(r["ticket"] == seal(q))
        else:
            q = dict(info, start=time.time_ns(), quota=quota)
            save(ticket, q)
            r = (
                post(slot, payload, key, policy["budget"]["seconds"])
                if payload
                else trial.call(msg)
            )
            r["ticket"] = seal(q)
            save(reply, r)
            print(
                slot,
                job,
                i,
                r.get("http"),
                r["status"],
                r.get("error", ""),
                r.get("finish", ""),
                r.get("tokens"),
                r["seconds"],
                flush=True,
            )
        if r["status"] != "rejected":
            return r["status"]
        if r["http"] != 429 or r.get("text") or r.get("tokens"):
            return "rejected"
        if i < prior:
            continue
        if r.get("error") == "exceeded_current_quota_error":
            return "rejected"
        time.sleep(min(45, 4 * 2 ** (i - prior)))
    return "rejected"


def subscription(state):
    limits = state["rateLimits"]
    c = limits.get("credits") or {}
    windows = [limits["primary"]] + (
        [limits["secondary"]] if limits.get("secondary") else []
    )
    return (
        state.get("ordinaryUsageAllowed") is True
        and limits.get("planType") in ("plus", "pro", "prolite")
        and c.get("hasCredits") is False
        and not c.get("unlimited")
        and all(
            type(w["usedPercent"]) == int
            and 0
            <= w["usedPercent"]
            < (95 if w.get("windowDurationMins") == 10080 else 80)
            for w in windows
        )
    )


def verified_quota():
    from types import FunctionType

    # Same account and model checks, with the weekly reserve from this campaign.
    query = FunctionType(
        trial.quota.__code__, dict(trial.quota.__globals__, covered=subscription)
    )
    for _ in range(4):
        try:
            info = query()
            need(
                info["model_available"] == SLOTS["astra"] == trial.MODEL
                and subscription(info)
            )
            return info
        except (ValueError, OSError, KeyError):
            time.sleep(5)
    raise RuntimeError("cannot confirm included subscription access")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("slot", choices=SLOTS)
    p.add_argument("directory", type=Path)
    p.add_argument("--allow-paid-api", action="store_true")
    p.add_argument("--jobs", type=int, default=3)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--extended", action="store_true")
    mode.add_argument("--groups", action="store_true")
    mode.add_argument("--specialist", action="store_true")
    p.add_argument("--select", default=".*")
    a = p.parse_args()
    need((a.slot != "astra") == a.allow_paid_api and 1 <= a.jobs <= 16)
    need(a.directory.is_dir() and not a.directory.stat().st_mode & 0o077)
    prefix = (
        "specialist-"
        if a.specialist
        else "groups-" if a.groups else ("extended-" if a.extended else "")
    )
    path = a.directory / (prefix + a.slot)
    path.mkdir(mode=0o700, exist_ok=True)
    need(not path.is_symlink() and not path.stat().st_mode & 0o077)
    policy = load(
        DATA / "specialist.json"
        if a.specialist
        else (
            DATA / "groups.json"
            if a.groups
            else DATA / "extended.json" if a.extended else PLAN
        )
    )
    need(
        (
            specialist()
            if a.specialist
            else timed_groups() if a.groups else extended() if a.extended else freeze()
        )
        == policy
    )
    trial.BUDGET = {**trial.BUDGET, **policy["budget"]}
    trial.INSTRUCTION = SYSTEM
    work = [
        (job, msg)
        for job, msg in packets()
        if job in policy["jobs"]
        and re.fullmatch(a.select, job)
        and not (a.slot == "astra" and not a.extended and job.endswith("-all"))
    ]
    need(work)
    with cf.ThreadPoolExecutor(a.jobs) as pool:
        if a.slot != "astra":
            # Refill as each task finishes instead of waiting for the slowest answer in a wave.
            it = iter(work)
            pending = set()
            stopped = False
            failures = 0
            while True:
                while not stopped and len(pending) < a.jobs:
                    item = next(it, None)
                    if item is None:
                        break
                    pending.add(pool.submit(dispatch, a.slot, path, *item, policy))
                if not pending:
                    break
                done, pending = cf.wait(pending, return_when=cf.FIRST_COMPLETED)
                for f in done:
                    status = f.result()
                    failures = failures + 1 if status == "transport" else 0
                    stopped = stopped or status == "rejected" or failures >= a.jobs
            if stopped:
                raise SystemExit("route unavailable, stopped")
            return
        for i in range(0, len(work), a.jobs):
            batch = work[i : i + a.jobs]
            quota = verified_quota() if a.slot == "astra" else None
            fs = [
                pool.submit(dispatch, a.slot, path, job, msg, policy, quota)
                for job, msg in batch
            ]
            statuses = [f.result() for f in fs]
            if "rejected" in statuses or all(
                x in ("invalid_session", "transport") for x in statuses
            ):
                raise SystemExit("route unavailable, stopped")


if __name__ == "__main__":
    main()

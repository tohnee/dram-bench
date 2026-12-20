"""Kimi API recovery. A Codex subscription job and a Kimi Code subscription job are out of scope."""

import argparse
import fcntl
import http.client
import json
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

from v20.source import digest, load, need, seal

from .collect import HOSTS, body, credential, dispatch
from .evidence import protocol
from .plan import SLOTS, SYSTEM, packets


def status(path, job, policy, msg):
    """Count complete attempts including timeouts. Ambiguous in-flight requests always block."""
    files = list(path.glob(job + ".*.request"))
    for i in range(len(files)):
        base = path / f"{job}.{i:02}"
        q = load(Path(str(base) + ".request"))
        need(
            q["model"] == SLOTS["kimi"]
            and q["slot"] == "kimi"
            and q["job"] == job
            and q["protocol"] == seal(policy)
            and q["prompt"] == digest(msg) == policy["jobs"][job]
            and q["system"] == digest(SYSTEM)
            and q["payload"] == digest(body("kimi", msg))
        )
        reply = Path(str(base) + ".response")
        if not reply.exists():
            return "unresolved"
        r = load(reply)
        need(r["ticket"] == seal(q))
        if (
            r["status"] == "rejected"
            and r["http"] == 429
            and not r.get("tokens")
            and not r.get("text")
        ):
            continue
        need(i == len(files) - 1)
        return "closed" if r["status"] != "rejected" else "blocked"
    return "unaccepted" if files else "unsent"


def jobs(home):
    msgs = dict(packets())
    for mode in ("primary", "extended", "groups", "specialist"):
        path = home / ("kimi" if mode == "primary" else mode + "-kimi")
        need(
            path.is_dir() and not path.is_symlink() and not path.stat().st_mode & 0o077
        )
        policy = protocol(mode)
        for job in sorted(policy["jobs"]):
            msg = msgs[job]
            yield status(path, job, policy, msg), path, job, msg, policy


def funded():
    """Read availability only. A positive balance cannot guarantee admission."""
    c = http.client.HTTPSConnection(HOSTS["kimi"], timeout=20)
    try:
        c.request(
            "GET",
            "/v1/users/me/balance",
            headers={
                "Authorization": "Bearer " + credential("kimi"),
                "Cache-Control": "no-cache",
            },
        )
        r = c.getresponse()
        need(r.status == 200, "balance unavailable")
        return Decimal(str(json.loads(r.read())["data"]["available_balance"])) > 0
    finally:
        c.close()


def resume(home, paid=False):
    queue = list(jobs(home))
    state = Counter(x[0] for x in queue)
    print(json.dumps(dict(state)), flush=True)
    if state["blocked"] or state["unresolved"]:
        return "busy"
    if not (state["unaccepted"] or state["unsent"]):
        return "complete"
    if not paid:
        return "pending"
    if not funded():
        return "waiting"
    for label, path, job, msg, policy in queue:
        if (home / "PAUSE").exists():
            return "paused"
        if label == "closed":
            continue
        outcome = dispatch("kimi", path, job, msg, policy)
        if outcome == "rejected":
            return "waiting"
        if outcome == "transport":
            return "check_route"
    return "complete"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("home", type=Path)
    p.add_argument("--allow-paid-api", action="store_true")
    p.add_argument(
        "--watch",
        action="store_true",
        help="back off automatically, then restart only unaccepted requests",
    )
    args = p.parse_args()
    need(
        not args.home.stat().st_mode & 0o077 and (not args.watch or args.allow_paid_api)
    )
    if not args.allow_paid_api:
        print(resume(args.home))
        return
    with (args.home / ".api-resume.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while not (args.home / "PAUSE").exists():
            result = resume(args.home, True)
            print(result, flush=True)
            if not args.watch or result not in ("busy", "waiting"):
                break
            time.sleep(900 if result == "waiting" else 120)


if __name__ == "__main__":
    main()

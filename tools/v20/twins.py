"""Same-input experiment. One subscription response, two original verifiers."""

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import native, panel, receipt, runner
from .source import DATA, MODELS, OUT, digest, load, need, public, save, seal, unique

LOCK = DATA / "twins.json"


def other(key):
    need(key.startswith("cvdp/"))
    return "verified/" + key.split("/", 1)[1]


def select(tasks, controls, excluded):
    jobs = {}
    for k, c in tasks.items():
        if not k.startswith("cvdp/") or c[0] != "code":
            continue
        v = other(k)
        if k in excluded or v in excluded:
            continue
        if not all(
            controls[s]["status"] == "verdict"
            and controls[s]["control"] == "starter"
            and controls[s]["passed"] is False
            for s in [k, v]
        ):
            continue
        msg = panel.question(c)
        if len(msg.encode()) > 100000 or msg != panel.question(tasks[v]):
            continue
        jobs[k] = digest(msg)
    return {k: jobs[k] for k in sorted(jobs, key=digest)}


def selected(tasks):
    def lines(name):
        with (OUT / name).open() as f:
            return {
                r["id"]: r for r in (json.loads(s, object_pairs_hook=unique) for s in f)
            }

    omit = set(lines("models.jsonl")) | {
        r["id"] for r in load(OUT / "timeout-probes.json")
    }
    keys = select(tasks, lines("controls.jsonl"), omit)
    need(len(keys) == 224 and len(set(keys.values())) == len(keys))
    return keys


def collect(home, tasks, keys, jobs):
    need(keys == load(LOCK) and list(keys) == sorted(keys, key=digest))
    need(home.is_dir() and home.is_absolute() and not home.stat().st_mode & 0o077)
    for k in keys:
        need(not (home / (digest(other(k)) + ".request")).exists(), "second request")
    policy = panel.protocol()
    panel.trial.MODEL = MODELS[0]
    panel.trial.INSTRUCTION = panel.INSTRUCTION
    stop = threading.Event()

    def request(k):
        if stop.is_set():
            return
        dest = home / (digest(k) + ".request")
        resp = home / (digest(k) + ".response")
        if dest.exists():
            need(
                load(dest)["prompt"] == keys[k]
                and load(dest)["protocol"] == seal(policy)
            )
            return
        need(not resp.exists())
        try:
            info = panel.trial.quota()
            need(info["model_available"] == MODELS[0] and panel.trial.covered(info))
        except Exception:
            stop.set()
            raise
        if stop.is_set():
            return
        msg = panel.question(tasks[k])
        need(digest(msg) == keys[k])
        save(
            dest,
            {
                "id": k,
                "model": MODELS[0],
                "protocol": seal(policy),
                "input": seal(public(tasks[k])),
                "prompt": keys[k],
                "instruction": digest(panel.INSTRUCTION),
                "start": time.time_ns(),
                "quota": info,
            },
        )
        res = panel.trial.call(msg)
        save(resp, res)
        if res["status"] == "invalid_session":
            stop.set()
        print(k, res["status"], res.get("tokens"), flush=True)

    todo = [k for k in keys if not (home / (digest(k) + ".request")).exists()]
    if todo:
        request(todo[0])
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(request, todo[1:]))
    need(not stop.is_set(), "invalid session or unavailable subscription")


def grade_one(key, home, tasks, keys):
    v = other(key)
    need(not (home / (digest(v) + ".request")).exists())
    need(
        keys[key]
        == digest(panel.question(tasks[key]))
        == digest(panel.question(tasks[v]))
    )
    output = receipt.read_codex(home, key, tasks[key])
    need(output and output["status"] != "incomplete")
    if output["submitted"]:
        body = load(home / (digest(key) + ".response"))["text"]
        need(digest(body) == output["answer"])
        try:
            result = native.evaluate(tasks[v], panel.answer(tasks[v], body))
        except native.Blocked as exc:
            result = {"status": str(exc)}
        except ValueError:
            result = {"status": "invalid_output"}
    else:
        result = {"status": "no_valid_submission"}

    def verdict(r, k):
        return dict(
            id=k,
            harness=seal(tasks[k][2]["harness"]),
            **{name: r[name] for name in ("status", "passed", "log_hash") if name in r},
        )

    record = {
        name: output[name]
        for name in (
            "model",
            "input",
            "protocol",
            "prompt",
            "receipt",
            "submitted",
            "response",
            "seconds",
            "tokens",
            "answer",
        )
        if name in output
    }
    record.update(cvdp=verdict(output, key), verified=verdict(result, v))
    return record


def replay(home, tasks, keys, path, wait, jobs):
    need(keys == load(LOCK) and home.is_dir() and 0 <= wait <= 86400)
    path.mkdir(parents=True, exist_ok=True)
    until = time.monotonic() + wait

    def work(k):
        record = grade_one(k, home, tasks, keys)
        save(path / (digest(k) + ".json"), record)
        print(
            k,
            *[
                (record[g]["status"], record[g].get("passed"))
                for g in ("cvdp", "verified")
            ],
            flush=True,
        )

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        while True:
            left = [k for k in keys if not (path / (digest(k) + ".json")).exists()]
            ready = [
                k
                for k in left
                if (home / (digest(k) + ".response")).is_file()
                and time.time() - (home / (digest(k) + ".response")).stat().st_mtime
                > 0.25
            ]
            list(pool.map(work, ready))
            if (
                len(left) == len(ready)
                or time.monotonic() >= until
                or (path / ".done").exists()
            ):
                return
            time.sleep(2)


def discordant(row):
    a, b = row["cvdp"], row["verified"]
    return a["status"] == b["status"] == "verdict" and a["passed"] != b["passed"]


def confirm(home, tasks, keys, path, wait):
    """Replay discordances in reverse order, on fresh files, with no new inference."""
    need(keys == load(LOCK) and home.is_dir() and 0 <= wait <= 86400)
    checks = path / "rechecks"
    checks.mkdir(parents=True, exist_ok=True)
    until = time.monotonic() + wait
    handled = set()
    while True:
        for k in keys:
            src = path / (digest(k) + ".json")
            if (
                k in handled
                or not src.is_file()
                or time.time() - src.stat().st_mtime < 0.2
            ):
                continue
            row = load(src)
            v = other(k)
            dest = checks / src.name
            if discordant(row) and not dest.exists():
                resp = load(home / (digest(k) + ".response"))
                body = resp["text"]
                need(digest(body) == row["answer"] and row["response"] == seal(resp))
                need(
                    digest(panel.question(tasks[k]))
                    == digest(panel.question(tasks[v]))
                    == keys[k]
                    == row["prompt"]
                )
                repeats = {
                    "answer": row["answer"],
                    "initial": seal(row),
                    "order": ["verified", "cvdp"],
                }
                for key in (v, k):
                    try:
                        r = native.evaluate(tasks[key], panel.answer(tasks[key], body))
                    except native.Blocked as exc:
                        r = {"status": str(exc)}
                    out = {s: r[s] for s in ["status", "passed", "log_hash"] if s in r}
                    repeats[key.split("/")[0]] = out
                save(dest, repeats)
                print(
                    "recheck",
                    k,
                    *(repeats[g].get("passed") for g in ("cvdp", "verified")),
                    flush=True,
                )
            handled.add(k)
        if (
            len(handled) == len(keys)
            or time.monotonic() >= until
            or (path / ".done").exists()
        ):
            return
        time.sleep(3)


def finalize(home, tasks, keys, path, destination):
    """Join all frozen keys, including never-started and interrupted requests."""
    need(keys == load(LOCK) and home.is_dir() and not destination.exists())
    merged = []
    for k, prompt in keys.items():
        v = other(k)
        stem = home / digest(k)
        need(not (home / (digest(v) + ".request")).exists())
        req = stem.with_suffix(".request")
        res = stem.with_suffix(".response")
        file = path / (digest(k) + ".json")
        if file.exists():
            row = load(file)
            need(
                row["receipt"] == seal(load(req)) and row["response"] == seal(load(res))
            )
            if row["submitted"]:
                need(row["answer"] == digest(load(res)["text"]))
        else:
            need(not res.exists(), "pending replay of " + k)
            state = "incomplete" if req.exists() else "unrequested"
            row = {
                "cvdp": {
                    "id": k,
                    "harness": seal(tasks[k][2]["harness"]),
                    "status": state,
                },
                "verified": {
                    "id": v,
                    "harness": seal(tasks[v][2]["harness"]),
                    "status": "no_valid_submission",
                },
                "model": MODELS[0],
                "prompt": prompt,
                "protocol": seal(panel.protocol()),
                "submitted": False,
                "input": seal(public(tasks[k])),
            }
            if req.exists():
                t = load(req)
                need(
                    t["prompt"] == prompt
                    and t["id"] == k
                    and t["protocol"] == row["protocol"]
                    and panel.trial.covered(t["quota"])
                )
                row["receipt"] = seal(t)
        if discordant(row):
            row["repeat"] = load(path / "rechecks" / file.name)
        merged.append(row)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x") as f:
        for row in merged:
            print(json.dumps(row, allow_nan=False, sort_keys=True), file=f)
    return len(merged)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument(
        "action", choices=("plan", "subscription-only", "replay", "finalize", "confirm")
    )
    a.add_argument("--home", type=Path)
    a.add_argument("--out", type=Path)
    a.add_argument("--result", type=Path)
    a.add_argument("--jobs", type=int, default=1)
    a.add_argument("--wait", type=int, default=0)
    x = a.parse_args()
    need(1 <= x.jobs <= 4)
    tasks = runner.frozen()
    keys = selected(tasks)
    if x.action == "plan":
        if LOCK.exists():
            need(load(LOCK) == keys)
        else:
            with LOCK.open("x") as f:
                json.dump(keys, f, indent=2)
                f.write("\n")
        print(len(keys), seal(keys))
    elif x.action == "confirm":
        confirm(x.home.resolve(), tasks, keys, x.out, x.wait)
    elif x.action == "finalize":
        print(finalize(x.home.resolve(), tasks, keys, x.out, x.result))
    elif x.action == "replay":
        replay(x.home.resolve(), tasks, keys, x.out, x.wait, x.jobs)
    else:
        collect(x.home.resolve(), tasks, keys, x.jobs)

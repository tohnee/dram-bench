"""Pack first attempts with full hashes. Only small public numeric submissions can leave the private directory."""

import json
import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from v19 import entry
from v20.source import ROOT, digest, load, need, seal

from .collect import WIRE, body, subscription
from .plan import (
    API_LIMIT,
    DATA,
    PLAN,
    SLOTS,
    SYSTEM,
    extended,
    freeze,
    packets,
    specialist,
    timed_groups,
)

PLANS = {
    "primary": PLAN,
    "extended": DATA / "extended.json",
    "groups": DATA / "groups.json",
    "specialist": DATA / "specialist.json",
}
OLD = {"first-all": "first", "trace-all": "timing"}


@lru_cache(None)
def protocol(mode):
    return load(PLANS[mode])


def index():
    msgs = dict(packets())
    need(
        freeze() == protocol("primary")
        and extended() == protocol("extended")
        and timed_groups() == protocol("groups")
    )
    result = {}
    for name, msg in msgs.items():
        packet = json.loads(msg)
        key = "tasks" if "tasks" in packet else "cases"
        result[name] = [x["id"] for x in packet[key]]
    return result


def template():
    for mode in PLANS:
        for slot in SLOTS:
            for job in sorted(protocol(mode)["jobs"]):
                yield mode, slot, job


def read_first(folder, name, policy, slot, msg=None, limit=API_LIMIT):
    rejects = []
    for i in range(len(list(folder.glob(name + ".*.request")))):
        f = folder / f"{name}.{i:02}"
        q = load(Path(str(f) + ".request"))
        r = load(Path(str(f) + ".response"))
        need(
            q["protocol"] == seal(policy)
            and q["slot"] == slot
            and q["job"] == name
            and q["system"] == digest(SYSTEM)
            and q["model"] == SLOTS[slot]
            and r["ticket"] == seal(q)
        )
        if msg is not None:
            need(
                q["prompt"] == digest(msg)
                and q["payload"]
                == (None if slot == "astra" else digest(body(slot, msg, limit)))
            )
        if slot == "astra":
            need(
                subscription(q["quota"])
                and q["quota"]["model_available"] == SLOTS[slot]
            )
        if r["status"] != "rejected":
            need(
                len(list(folder.glob(name + ".*.request"))) == i + 1, "unexpected retry"
            )
            return q, r, rejects
        need(r["http"] == 429 and not r.get("tokens") and not r.get("text"))
        rejects.append(seal(r))
    raise ValueError("no accepted generation")


def numeric(text, job, ids):
    a = entry.parse(text)
    need(a.keys() <= set(ids), "unknown answer ID")
    if job.startswith("first-"):
        need(
            (job != "first-all" or set(a) == set(ids))
            and all(type(v) == int for v in a.values())
        )
        gold = load(ROOT / "data/v20/boundaries.json")
        for k, v in a.items():
            need(v == -1 or gold["after"][k] < v <= gold["after"][k] + 1024)
    elif job == "trace-all":
        from v20 import runner

        runner.trace_grade(a, runner.timing()[0]["pin"])
    elif job.startswith("foundation-"):
        for v in a.values():
            need(
                type(v) == dict
                and set(v) == {"value", "unit"}
                and type(v["value"]) in (Decimal, int)
            )
            need(
                type(v["unit"]) == str
                and re.fullmatch(r"[A-Za-z0-9µμ/%Ω·°²^.* -]{1,20}", v["unit"])
            )
    else:
        for v in a.values():
            need(
                type(v) == list
                and len(v) <= 100
                and all(type(n) in (bool, int) for n in v)
            )
    return a


def verify_row(x, ids):
    mode, slot, job = (x[k] for k in ("mode", "slot", "job"))
    policy = protocol(mode)
    need(
        x["prompt"] == policy["jobs"][job]
        and x["model"] == SLOTS[slot]
        and x["policy"] == seal(policy)
    )
    need(
        x["status"]
        in {
            "ok",
            "invalid_output",
            "incomplete",
            "transport",
            "invalid_session",
            "timeout",
            "over_budget",
            "unaccepted",
            "unsent",
        }
    )
    if x["status"] in ("unaccepted", "unsent"):
        need(
            slot == "kimi"
            and mode in ("primary", "specialist")
            and x["tokens"] is None
            and x["seconds"] is None
        )
        need(
            bool(x["rejected"]) == (x["status"] == "unaccepted")
            and x["response"] is None
            and "submission" not in x
        )
        return {}
    need(x["origin"] in ("v20", "v21") and x["response"])
    if x.get("origin") == "v20":
        need(mode == "primary" and slot == "astra" and job in OLD)
        old = load(ROOT / f"results/v20/{OLD[job]}.json")
        need(x == prior(job, old))
    if x["status"] in ("ok", "invalid_output"):
        need(
            0 <= x["seconds"] <= policy["budget"]["seconds"]
            and 0 < x["tokens"] <= policy["budget"]["tokens"]
        )
        if x["origin"] != "v20":
            need(
                x["input"] + x["output"] == x["tokens"]
                and 0 <= x["output"] <= API_LIMIT
                and x["input"] > 0
            )
            if slot != "astra":
                need(
                    x["finish"] == "stop"
                    and x["http"] == 200
                    and (
                        x["wire"] == WIRE[slot]
                        or (
                            slot == "deepseek"
                            and re.fullmatch(r"deepseek-v4\.1-flash(-\d+)?", x["wire"])
                        )
                    )
                )
    if x["status"] != "ok":
        need("submission" not in x)
        return {}
    need(digest(x["submission"]) == x["answer"])
    return numeric(x["submission"], job, ids)


def prior(job, y):
    text = json.dumps(y["predictions"], sort_keys=True)
    return {
        "origin": "v20",
        "mode": "primary",
        "slot": "astra",
        "job": job,
        "model": y["model"],
        "policy": seal(protocol("primary")),
        "prompt": y["prompt"],
        "seconds": y["seconds"],
        "status": y["status"],
        "response": y["response"],
        "tokens": y["tokens"],
        "answer": digest(text),
        "submission": text,
    }


def deferred(folder, mode, job, msg):
    from .resume import status

    policy = protocol(mode)
    label = status(folder, job, policy, msg)
    if label == "closed":
        return None
    need(label in ("unsent", "unaccepted"), "do not snapshot unresolved calls")
    missing = []
    for p in sorted(folder.glob(job + ".*.response")):
        r = load(p)
        need(
            r["status"] == "rejected"
            and r["http"] == 429
            and r["error"] == "exceeded_current_quota_error"
        )
        missing.append(seal(r))
    return {
        "origin": "v21",
        "mode": mode,
        "job": job,
        "slot": "kimi",
        "model": SLOTS["kimi"],
        "status": label,
        "policy": seal(policy),
        "prompt": digest(msg),
        "tokens": None,
        "seconds": None,
        "response": None,
        "rejected": missing,
    }


def collect(home, allow_pending=False):
    ids = index()
    need(ids == load(DATA / "index.json"))
    need(specialist() == protocol("specialist"))
    messages = dict(packets())
    for mode, slot, job in template():
        if mode == "primary" and slot == "astra" and job in OLD:
            yield prior(job, load(ROOT / f"results/v20/{OLD[job]}.json"))
            continue
        d = home / (slot if mode == "primary" else mode + "-" + slot)
        if allow_pending and slot == "kimi" and mode in ("primary", "specialist"):
            pending = deferred(d, mode, job, messages[job])
            if pending:
                yield pending
                continue
        q, r, rejects = read_first(d, job, protocol(mode), slot, messages[job])
        x = {
            "origin": "v21",
            "mode": mode,
            "slot": slot,
            "job": job,
            "model": SLOTS[slot],
            "policy": q["protocol"],
            "prompt": q["prompt"],
            "seconds": round(r["seconds"], 4),
            "status": r["status"],
            "tokens": r.get("tokens"),
            "start_ns": q["start"],
            "receipt": r["ticket"],
            "response": seal(r),
            "payload": q["payload"],
            "rejected": rejects,
        }
        if slot == "astra":
            if x["status"] == "ok":
                need(r["exit"] == 0)
        else:
            x.update(
                wire=r.get("reply_model"), http=r.get("http"), finish=r.get("finish")
            )
        u = r.get("usage")
        if u:
            x.update(
                input=u.get("input_tokens", u.get("prompt_tokens")),
                output=u.get("output_tokens", u.get("completion_tokens")),
                reasoning=u.get("reasoning_tokens", u.get("reasoning_output_tokens")),
            )
        if x["status"] == "ok":
            x["answer"] = digest(r["text"])
            try:
                numeric(r["text"], job, ids[job])
                x["submission"] = r["text"]
            except (TypeError, ValueError, KeyError):
                x["status"] = "invalid_output"
        verify_row(x, ids[job])
        yield x

"""Regrade original first answers. Never read model-supplied scores from disk."""

import itertools
from pathlib import Path

from . import native, panel
from .source import MODELS, bank, digest, load, need, public, save, seal


def read_codex(home, key, card, defer=False):
    tag = digest(key)
    req = home / (tag + ".request")
    ans = home / (tag + ".response")
    if not req.is_file():
        return None
    ticket = load(req)
    policy = panel.protocol()
    need(
        ticket["id"] == key
        and ticket["input"] == seal(public(card))
        and ticket["prompt"] == digest(panel.question(card))
        and ticket["protocol"] == seal(policy)
    )
    need(
        ticket["model"] == MODELS[0]
        and ticket["instruction"] == digest(panel.INSTRUCTION)
    )
    need(
        ticket["quota"]["model_available"] == MODELS[0]
        and panel.trial.covered(ticket["quota"])
    )
    rec = {
        "model": MODELS[0],
        "id": key,
        "protocol": ticket["protocol"],
        "input": ticket["input"],
        "prompt": ticket["prompt"],
        "receipt": seal(ticket),
        "submitted": False,
    }
    if not ans.exists():
        return rec | {"status": "incomplete"}
    resp = load(ans)
    rec.update(
        response=seal(resp),
        seconds=round(resp["seconds"], 3),
        tokens=resp.get("tokens"),
    )
    if resp["status"] != "ok":
        return rec | {"status": resp["status"]}
    need(
        type(resp["tokens"]) == int
        and 0 < resp["tokens"] <= policy["budget"]["tokens"]
        and 0 <= resp["seconds"] <= policy["budget"]["seconds"]
        and resp["exit"] == 0
    )
    rec.update(submitted=True, answer=digest(resp["text"]))
    try:
        r = native.evaluate(card, panel.answer(card, resp["text"]), defer)
    except native.Blocked as exc:
        r = {"status": str(exc)}
    except ValueError:
        r = {"status": "invalid_output"}
    r.pop("detail", None)
    return rec | r


def batch(home, name, path):
    tasks = bank()
    records = []
    for k in panel.batch(name):
        rec = read_codex(home, k, tasks[k], defer=True)
        if rec:
            records.append(rec)
            print(k, rec["status"], rec.get("passed"), flush=True)
    pending = {r["id"]: r for r in records if "_analysis" in r}
    if pending:
        native.analyze(pending)
    if name == "pilot":
        # A separately spawned native subagent does not provide CLI token accounting.
        key = panel.protocol()["pilot"][0]
        card = tasks[key]
        body = (home.parent / "lifo.v").read_text()
        try:
            r = native.evaluate(card, {"candidate.sv": body})
        except native.Blocked as exc:
            r = {"status": str(exc)}
        r.pop("detail", None)
        records.append(
            dict(
                model=MODELS[0],
                id=key,
                input=seal(public(card)),
                answer=digest(body),
                submitted=True,
                independent_smoke=True,
                tokens=None,
                seconds=None,
                **r,
            )
        )
        print(key, r, flush=True)
    save(path, records)


def panel_table(keys, records):
    """Return marginal coverage. Pair only like-for-like complete runs."""
    need(keys and len(keys) == len(set(keys)))
    slots = {m: {} for m in MODELS}
    plan = seal(panel.protocol())
    seen = set()
    for r in records:
        m, k = r["model"], r["id"]
        need(
            m in slots and k in keys and (m, k) not in seen,
            "unknown or repeated result",
        )
        seen.add((m, k))
        if r.get("independent_smoke"):
            continue
        need(r["protocol"] == plan and type(r["submitted"]) == bool)
        if r["status"] not in ("verdict", "metric"):
            need(r.get("passed") is None)
        if r.get("submitted"):
            need(
                type(r["tokens"]) == int
                and 0 < r["tokens"] <= 64000
                and type(r["seconds"]) in (int, float)
                and 0 <= r["seconds"] <= 240
            )
        if r["status"] == "verdict":
            need(type(r.get("passed")) == bool and r["submitted"])
        if r["status"] == "metric":
            need(
                r.get("metric") == "BLEU-2"
                and type(r["value"]) in (float, int)
                and 0 <= r["value"] <= 1
                and r["submitted"]
            )
        slots[m][k] = r
    out = {}
    for m, rows in slots.items():
        valid = [r for r in rows.values() if r["status"] == "verdict"]
        bleu = [r["value"] for r in rows.values() if r["status"] == "metric"]
        out[m] = {
            "planned": len(keys),
            "submitted": sum(bool(x["submitted"]) for x in rows.values()),
            "valid_binary": len(valid),
            "passed": sum(x["passed"] for x in valid) if valid else None,
            "valid_bleu": len(bleu),
            "mean_bleu2": round(sum(bleu) / len(bleu), 6) if bleu else None,
        }
    pairs = []
    for m, n in itertools.combinations(MODELS, 2):
        a, b = slots[m], slots[n]
        if set(a) != set(keys) or set(b) != set(keys):
            continue
        for k in keys:
            need(
                a[k]["input"] == b[k]["input"] and a[k]["prompt"] == b[k]["prompt"],
                "unmatched items",
            )
        if all(a[k]["status"] == b[k]["status"] == "verdict" for k in keys):
            d = [int(a[k]["passed"]) - int(b[k]["passed"]) for k in keys]
            pairs.append(
                {
                    "first": m,
                    "second": n,
                    "wins": d.count(1),
                    "losses": d.count(-1),
                    "ties": d.count(0),
                }
            )
        if all(a[k]["status"] == b[k]["status"] == "metric" for k in keys):
            pairs.append(
                {
                    "first": m,
                    "second": n,
                    "mean_bleu_delta": sum(a[k]["value"] - b[k]["value"] for k in keys)
                    / len(keys),
                }
            )
    return {"by_model": out, "matched": pairs, "rankable": False}


if __name__ == "__main__":
    import sys

    batch(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))


def cross(home):
    from .source import cv

    tasks = bank()
    rows = []
    for source in ("cvdp", "verified"):
        key = source + "/" + cv.TASK
        ticket = load(home / (digest(key) + ".request"))
        raw = load(home / (digest(key) + ".response"))
        need(
            ticket["prompt"] == digest(panel.question(tasks[key]))
            and raw["status"] == "ok"
        )
        text = raw["text"]
        for verifier in ("cvdp", "verified"):
            target = verifier + "/" + cv.TASK
            r = native.evaluate(tasks[target], panel.answer(tasks[key], text))
            r.pop("detail", None)
            rows.append(
                dict(
                    source=source,
                    verifier=verifier,
                    answer=digest(text),
                    harness=seal(tasks[target][2]["harness"]),
                    **r,
                )
            )
    return rows

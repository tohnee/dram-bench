"""Offline matching of provider first-response exports. No vendor keys or network."""

from pathlib import Path

from . import native, panel, receipt, runner
from . import source as s
from .source import DATA, MODELS, OUT, cv, digest, load, need, public, save, seal


def eligible(row):
    """Apply only the primary control decision, never a supplementary probe."""
    kind = row["control"]
    if kind == "paired":
        return (
            row["status"] == "paired"
            and runner.qualified(row["oracle"], row["starter"])
            and row.get("isolated", {}).get("passed") is True
        )
    if kind == "starter":
        return row["status"] == "verdict" and row.get("passed") is False
    if kind == "reference":
        return row["status"] == "verdict" and row.get("passed") is True
    return (
        kind == "identity"
        and row["status"] == "metric"
        and row.get("dual_pass") is True
        and row.get("empty_value") == 0
    )


def checked_controls():
    from .audit import lines

    ledger = OUT / "controls.jsonl"
    manifest = s.load(OUT / "manifest.json")
    need(
        cv.sha(ledger) == manifest["results/v20/controls.jsonl"],
        "changed control ledger",
    )
    rows = lines(ledger)
    controls = {r["id"]: r for r in rows}
    need(len(controls) == len(rows) == 1264)
    return controls


def freeze(keys, tasks, dest=None):
    need(
        type(keys) == list and keys and len(set(keys)) == len(keys),
        "unknown or repeated public task",
    )
    controls = checked_controls()
    visible = {}
    hashes = {}
    if dest is not None:
        need(not dest.exists())
    catalog = {x["id"]: x for x in load(DATA / "catalog.json")}
    for key in keys:
        need(key in catalog and not key.startswith("extension/"))
        card = tasks[key]
        need(eligible(controls[key]), "primary control not qualified: " + key)
        need(seal(public(card)) == catalog[key]["input_hash"], "changed public context")
        msg = panel.question(card)
        need(
            len(msg.encode()) <= 100000,
            "requires agent workspace, not one-turn calibration",
        )
        visible[key] = msg
        hashes[key] = {
            "input": catalog[key]["input_hash"],
            "prompt": digest(msg),
            "control": seal(controls[key]),
            "harness": catalog[key]["harness"],
        }
    plan = {
        "grading_code": {
            x.name: cv.sha(x) for x in sorted(Path(__file__).parent.glob("*.py"))
        },
        "protocol": seal(panel.protocol()),
        "instruction": digest(panel.INSTRUCTION),
        "tasks": hashes,
    }
    plan["pin"] = seal(plan)
    if dest is not None:
        dest.mkdir(parents=True, mode=0o700)
        save(dest / "plan.json", plan)
        save(
            dest / "visible.json",
            {"instruction": panel.INSTRUCTION, "prompts": visible},
        )
    return plan


def validate(row, plan):
    fields = {
        "id",
        "model",
        "pin",
        "prompt",
        "answer",
        "answer_sha256",
        "tokens",
        "seconds",
        "turns",
        "tools",
        "extra_spend",
        "subscription_only",
        "session",
    }
    need(
        type(row) == dict and row.keys() == fields and row["model"] in MODELS,
        "invalid first-response schema",
    )
    k = row["id"]
    need(
        row["pin"] == plan["pin"]
        and k in plan["tasks"]
        and row["prompt"] == plan["tasks"][k]["prompt"],
        "different input",
    )
    need(
        type(row["session"]) == str
        and row["session"].strip()
        and type(row["answer"]) == str
        and digest(row["answer"]) == row["answer_sha256"]
    )
    limits = panel.protocol()["budget"]
    need(row["subscription_only"] is True)
    for name in ("turns", "tools", "extra_spend"):
        need(type(row[name]) == int and row[name] == limits[name])
    need(type(row["tokens"]) == int and 0 < row["tokens"] <= limits["tokens"])
    need(
        type(row["seconds"]) in (int, float)
        and 0 <= row["seconds"] <= limits["seconds"]
    )


def regrade(plan, rows, tasks):
    need(
        type(rows) == list and rows and plan == freeze(list(plan["tasks"]), tasks),
        "changed plan",
    )
    seen = set()
    sessions = set()
    out = []
    for row in rows:
        validate(row, plan)
        pair = (row["model"], row["id"])
        need(
            pair not in seen and row["session"] not in sessions,
            "duplicate or reused session",
        )
        seen.add(pair)
        sessions.add(row["session"])
    for row in rows:
        k = row["id"]
        card = tasks[k]
        try:
            result = runner.grade(card, panel.answer(card, row["answer"]))
        except (ValueError, native.Blocked):
            result = {"status": "invalid_output", "passed": None}
        out.append(
            dict(
                model=row["model"],
                id=k,
                input=plan["tasks"][k]["input"],
                prompt=row["prompt"],
                protocol=plan["protocol"],
                tokens=row["tokens"],
                seconds=row["seconds"],
                submitted=True,
                answer=row["answer_sha256"],
                receipt=seal(row),
                **result,
            )
        )
    return {
        "declared_metadata_only": True,
        "receipts": out,
        "summary": receipt.panel_table(list(plan["tasks"]), out),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(prog="python -m v20.compare")
    parser.add_argument("action", choices=("freeze", "regrade"))
    parser.add_argument("plan_or_keys", type=Path)
    parser.add_argument("path", type=Path)
    parser.add_argument("--result", type=Path)
    a = parser.parse_args()
    tasks = runner.frozen()
    data = load(a.plan_or_keys)
    if a.action == "freeze":
        print(freeze(data, tasks, a.path)["pin"])
    else:
        need(
            a.result is not None and not a.result.exists(), "fresh result path required"
        )
        save(a.result, regrade(data, load(a.path), tasks))

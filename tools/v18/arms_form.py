"""Offline four-arm forms. Only the custodian runs prepare. No scores, keys or network."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

from v6.seal import private, unique, valid
from v11.core import encode, output, require, sha
from v16.field_control import exact, integer
from v17 import cohort

from v18 import arms

SCHEMA = "dram-shadow-form-v18"


def prepare(role, directory, ledger_pin, protocol_pin, features_ref, model_ref=None):
    """Derive a separate envelope for each authorized reviewer before adjudication."""
    require(role in arms.HUMANS and (model_ref is None) == (role == "senior"))
    ev, book, lock, *_ = cohort.begin(directory, ledger_pin)
    p, budgets, costs, credentials = arms.protocol(
        ev, book, lock, ledger_pin, protocol_pin
    )
    ev.phase = "decision"
    ev.allowed_enrolled = set()
    packet = arms.project_inputs(
        lock, p, ev.original(features_ref, True), costs, budgets
    )
    form = {
        "schema": SCHEMA,
        "role": role,
        "protocol_sha256": protocol_pin,
        "input": packet,
        "input_sha256": sha(encode(packet)),
        "reviewer_key_sha256": sha(bytes.fromhex(credentials[role]["key"])),
        "max_human_seconds": p["max_human_seconds"],
        "advice_sha256": None,
    }
    if role == "assisted":
        ev.phase = "arms-decided"
        # No need for rule actions or any other arm's judgment to check model coverage.
        roster = {d: None for d, _, _ in costs.values()}
        arms.validate_receipt(
            ev,
            "model",
            model_ref,
            credentials["model"],
            p,
            protocol_pin,
            form["input_sha256"],
            {},
            roster,
            costs,
            budgets,
            lock["frame"]["decision_hour"],
        )
        record = ev.parsed[model_ref["sha256"]]
        form.update(
            model_key=credentials["model"]["key"],
            advice_sha256=model_ref["sha256"],
            advice=record,
        )
    verify(role, form)
    return form


def verify(role, form):
    """Recheck the model signature offline. The externally supplied envelope pin anchors keys."""
    require(role in arms.HUMANS)
    exact(
        form,
        "schema role protocol_sha256 input input_sha256 reviewer_key_sha256 max_human_seconds advice_sha256"
        + (" model_key advice" if role == "assisted" else ""),
    )
    require(
        form["role"] == role
        and form["schema"] == SCHEMA
        and valid(form["protocol_sha256"])
        and valid(form["reviewer_key_sha256"])
        and integer(form["max_human_seconds"]) > 0
    )
    packet = form["input"]
    exact(packet, "columns horizon_hours min_lead_hours hold_ppm review_seconds cases")
    require(form["input_sha256"] == sha(encode(packet)))
    require(
        type(packet["columns"]) is list
        and packet["columns"]
        and set(packet["columns"]) <= cohort.FEATURES
    )
    require(0 < integer(packet["min_lead_hours"]) <= integer(packet["horizon_hours"]))
    require(0 < integer(packet["hold_ppm"]) < 1_000_000)
    require(type(packet["cases"]) is list and packet["cases"])
    families = set()
    aliases = set()
    for r in packet["cases"]:
        exact(r, "alias family seconds values")
        require(
            valid(r["alias"])
            and r["alias"] not in aliases
            and r["family"] in cohort.FAMILIES
        )
        require(
            integer(r["seconds"]) > 0
            and type(r["values"]) is list
            and len(r["values"]) == len(packet["columns"])
        )
        for v in r["values"]:
            integer(v)
        families.add(r["family"])
        aliases.add(r["alias"])
    require(
        type(packet["review_seconds"]) is dict
        and set(packet["review_seconds"]) == families
    )
    for b in packet["review_seconds"].values():
        require(integer(b) > 0)
    if role == "senior":
        require(form["advice_sha256"] is None)
        return
    receipt = form["advice"]
    exact(receipt, "payload signature")
    require(form["advice_sha256"] == sha(encode(receipt)))
    z = receipt["payload"]
    exact(
        z,
        "schema role protocol_sha256 input_sha256 advice_sha256 start_second finish_second human_seconds model_tokens session actions usage_source",
    )
    # Do not expose an identifying filename through the signed link to the private meter.
    exact(z["usage_source"], "file sha256")
    require(
        z["usage_source"]["file"]
        in ("arms-decided/log-model", "arms-decided/model-usage.json")
        and valid(z["usage_source"]["sha256"])
    )
    require(
        z["schema"] == arms.SCHEMA
        and z["role"] == "model"
        and z["advice_sha256"] is None
        and z["protocol_sha256"] == form["protocol_sha256"]
        and z["input_sha256"] == form["input_sha256"]
    )
    arms.signed(form["model_key"], receipt["signature"], z)
    require(budget(packet, z["actions"])["ready"])


def budget(packet, actions):
    """An unanswered item is never assumed released."""
    require(type(actions) is list)
    cases = {r["alias"]: r for r in packet["cases"]}
    counts = Counter(r["family"] for r in cases.values())
    usage = {
        k: {
            "reserved_seconds": 0,
            "remaining_seconds": v,
            "unanswered": 0,
            "held": 0,
            "max_held": counts[k] * packet["hold_ppm"] // 1_000_000,
        }
        for k, v in packet["review_seconds"].items()
    }
    for action in actions:
        exact(action, "alias release")
        require(valid(action["alias"]) and action["alias"] in cases)
        case = cases.pop(action["alias"])
        group = usage[case["family"]]
        release = action["release"]
        require(type(release) is bool or release is None)
        if release is None:
            group["unanswered"] += 1
        elif not release:
            group["held"] += 1
            group["reserved_seconds"] += case["seconds"]
            group["remaining_seconds"] -= case["seconds"]
    require(not cases)
    return {
        "products": usage,
        "ready": all(
            u["remaining_seconds"] == 0
            and u["unanswered"] == 0
            and u["held"] <= u["max_held"]
            for u in usage.values()
        ),
    }


def template(form):
    return {
        "form_sha256": sha(encode(form)),
        "actions": [
            {"alias": r["alias"], "release": None} for r in form["input"]["cases"]
        ],
    }


def review(form, answers):
    exact(answers, "form_sha256 actions")
    require(answers["form_sha256"] == sha(encode(form)))
    return budget(form["input"], answers["actions"])


def draft(form, answers):
    verify(form["role"], form)
    require(review(form, answers)["ready"])
    return {
        "unsigned": True,
        **{
            k: form[k]
            for k in ("role", "protocol_sha256", "input_sha256", "advice_sha256")
        },
        **answers,
    }


def save(filename, data):
    full = Path(filename).absolute()
    require(not full.is_symlink())
    target = private(full)
    with os.fdopen(
        os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
    ) as f:
        f.write(encode(data))
    return sha(encode(data))


def read(filename, pin=None):
    path = Path(filename)
    require(not path.is_symlink())
    p = private(path)
    require(p.is_file())
    raw = p.read_bytes()
    if pin is not None:
        require(sha(raw) == pin)
    data = json.loads(raw, object_pairs_hook=unique)
    if pin is not None:
        require(sha(encode(data)) == pin)
    return data


def main():
    cli = argparse.ArgumentParser()
    commands = cli.add_subparsers(dest="op", required=True)
    for op in ("prepare", "view", "check", "draft"):
        sub = commands.add_parser(op)
        sub.add_argument("role", choices=arms.HUMANS)
        if op == "prepare":
            for name in (
                "root",
                "ledger",
                "protocol",
                "features",
                "features_pin",
                "output",
            ):
                sub.add_argument(name)
            sub.add_argument("--model", nargs=2, metavar=("FILE", "PIN"))
        else:
            sub.add_argument("form")
            sub.add_argument("pin")
            sub.add_argument("answers")
            if op == "draft":
                sub.add_argument("output")
    a = cli.parse_args()
    if a.op == "prepare":
        advice = {"file": a.model[0], "sha256": a.model[1]} if a.model else None
        form = prepare(
            a.role,
            a.root,
            a.ledger,
            a.protocol,
            {"file": a.features, "sha256": a.features_pin},
            advice,
        )
        output({"role": a.role, "form_sha256": save(a.output, form)})
        return
    form = read(a.form, a.pin)
    verify(a.role, form)
    if a.op == "view":
        blank = template(form)
        save(a.answers, blank)
        display = {
            "role": a.role,
            "max_human_seconds": form["max_human_seconds"],
            "input": form["input"],
            "budget": review(form, blank),
        }
        if a.role == "assisted":
            display["model_actions"] = form["advice"]["payload"]["actions"]
        output(display)
        return
    answers = read(a.answers)
    output(review(form, answers))
    if a.op == "draft":
        save(a.output, draft(form, answers))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise SystemExit(
            "Invalid or incomplete blinded form. No signed receipt issued."
        ) from None

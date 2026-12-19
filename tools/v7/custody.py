"""Offline only. All paths for operational data must be outside the checkout."""

import json
import math
import os
import sys
from pathlib import Path

from v5 import compliance as base
from v6 import seal
from v6.seal import digest, encode, private, read, require


def evidence(root, x):
    f = Path(x["file"])
    require(not f.is_absolute())
    p = (root / f).resolve(strict=True)
    require(p.is_relative_to(root.resolve()) and p.is_file() and p.stat().st_size)
    require(seal.sha(p.read_bytes()) == x["sha256"])
    return x["sha256"]


def standard(root, pin, pins):
    plan = read(root / "plan.json")
    require(plan["type"] == "local-review" and len(pins) == 2)
    for k in ("rights", "errata"):
        evidence(root, plan[k])
    for r in plan["requirements"]:
        for k in ("precondition", "stimulus", "observation", "verdict"):
            base.text(r[k])
    result = base.review(root, pin, pins)
    # Each signed witness must also bind the raw observation and boundary verdict.
    for record in read(root / "observations.json")["results"]:
        for w in record["witnesses"]:
            ev = read(root / w["file"])
            raw = read(root / ev["raw"]["file"])
            require(encode(raw["obs"]) == encode(ev["points"]))
            for k in ("origin", "version", "run_id"):
                require(raw[k] == ev[k])
    return dict(result, global_coverage=None, enterprise_review="pending")


def regrade(root, records, pins, models):
    cases = {x["id"]: x for x in seal.queue()}
    require(
        set(records) <= cases.keys()
        and all(set(m) <= cases.keys() for m in models.values())
    )
    decisions = {}
    scores = {k: 0 for k in models}
    n = 0
    for k, votes in records.items():
        for v in votes:
            p = v["payload"]
            evidence(root, {"file": p["file"], "sha256": p["evidence_sha256"]})
        require(
            votes[0]["payload"]["evidence_sha256"]
            != votes[1]["payload"]["evidence_sha256"]
        )
        res = decisions[k] = seal.adjudicate(cases[k], votes, pins)
        if res["decision"] == "exclude":
            continue
        n += 1
        for m, answers in models.items():
            scores[m] += encode(answers.get(k)) == encode(cases[k][res["decision"]])
    return {
        "pending": sorted(cases.keys() - records.keys()),
        "decisions": decisions,
        "eligible": n,
        "scores": scores,
        "run_sha256": digest([records, models]),
        "production_authority": False,
    }


def import_events(root, plan, frozen, key):
    require(digest(plan) == frozen and plan["scope"] == "internal-review")
    require(
        type(plan["trained_through"]) == int
        and plan["trained_through"] < plan["cutoff"]
    )
    rights = evidence(root, plan["rights"])
    protocol = evidence(root, plan["protocol"])
    seen = {rights, protocol}
    rows = []
    for r in plan["events"]:
        require(
            r["step"] in ("CP", "FT")
            and r["exposed"] is False
            and r["origin"] == "ticket"
        )
        require(type(r["resolved"]) == int and (not r["critical"] or r["truth"] == "B"))
        a = evidence(root, r["ticket"])
        b = evidence(root, r["closure"])
        require(a != b and not seen.intersection((a, b)))
        seen.update((a, b))
        lin = r["lineage"]
        require(set(lin) == {"design", "cause", "lot", "wafer", "tool"})
        for v in lin.values():
            base.text(v)
        xs = r["observations"]
        require(
            type(xs) == list
            and all(type(x) in (int, float) and math.isfinite(x) for x in xs)
        )
        for prev in rows:
            require(len(xs) == len(prev["observations"]))
            require(
                not all(
                    math.isclose(x, y, rel_tol=1e-5, abs_tol=1e-5)
                    for x, y in zip(xs, prev["observations"])
                )
            )
        rows.append(
            dict(r, groups=[k + "=" + v for k, v in lin.items()], artifact_sha256=a)
        )
    return seal.freeze(
        dict(plan, events=rows, rights_sha256=rights, protocol_sha256=protocol), key
    )


def grade(rel, c, pin, key, pred, retired):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    require(
        seal.sha(encode(rel) + c) == pin
        and type(retired) == list
        and len(set(retired)) == len(retired)
    )
    raw = json.loads(AESGCM(key).decrypt(c[:12], c[12:], encode(rel)))
    truth = raw["truth"]
    require(type(pred) == dict and (pred.keys() | set(retired)) <= truth.keys())
    require(all(a in ("A", "B", "abstain") for a in pred.values()))
    rows = [
        (pred.get(i), y, crit) for i, (y, crit) in truth.items() if i not in retired
    ]
    require(rows)
    return {
        "n": len(rows),
        "retired": len(retired),
        "correct": sum(a == y for a, y, _ in rows),
        "unsafe_release": sum(a == "A" and y == "B" for a, y, _ in rows),
        "false_hold": sum(a == "B" and y == "A" for a, y, _ in rows),
        "critical": sum(c for a, y, c in rows),
        "critical_handled": sum(c and a in ("A", "B") for a, y, c in rows),
        "critical_wrong": sum(c and a == "A" for a, y, c in rows),
        "missing": sum(a is None for a, y, c in rows),
        "abstain": sum(a == "abstain" for a, y, c in rows),
        "retired_sha256": digest(sorted(retired)),
        "automation_eligible": False,
    }


def main(args):
    os.umask(0o077)
    op, d, *args = args
    d = private(d)
    require(d.is_dir())
    if op == "standard":
        return standard(d, args[0], args[1:])
    if op == "regrade":
        return regrade(d, read(d / "votes.json"), args, read(d / "predictions.json"))
    pin, k, out, *rest = args
    k = private(k)
    out = private(out)
    require(
        not k.is_relative_to(out)
        and not k.is_relative_to(d)
        and k.stat().st_mode & 0o077 == 0
    )
    key = k.read_bytes()
    if op == "freeze":
        rel, c, commit = import_events(d, read(d / "plan.json"), pin, key)
        out.mkdir(mode=0o700)
        (out / "prompts.json").write_bytes(encode(rel))
        (out / "truth.enc").write_bytes(c)
        return {"commitment": commit}
    require(op == "score")
    retired = read(d / "retired.json")
    require(digest(retired) == rest[0])
    return grade(
        read(out / "prompts.json"),
        (out / "truth.enc").read_bytes(),
        pin,
        key,
        read(d / "answers.json"),
        retired,
    )


if __name__ == "__main__":
    print(encode(main(sys.argv[1:])).decode())

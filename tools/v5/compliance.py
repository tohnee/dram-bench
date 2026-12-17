"""Offline evidence gate for a *declared* scope. Never certifies a standard."""

import hashlib
import re
import subprocess
from pathlib import Path

from v4.panel import check, digest, read, save

AXES = (
    "part",
    "speed",
    "organization",
    "density",
    "temperature",
    "mode",
    "voltage",
    "clock",
    "topology",
)
KINDS = {
    "min": {"minus": False, "at": True, "plus": True},
    "max": {"minus": True, "at": True, "plus": False},
    "state": {"legal": True, "illegal": False, "recovery": True},
    "electrical": {"inside": True, "outside": False, "edge": True},
    "function": {"nominal": True, "fault": False, "recovery": True},
}


def text(x):
    check(
        type(x) == str
        and x.strip() == x
        and x.casefold() not in {"", "tbd", "unknown", "?", "n/a", "none"},
        "missing field",
    )


def indexed(xs):
    check(type(xs) == list and xs, "empty inventory")
    for x in xs:
        check(
            type(x) == dict and re.fullmatch(r"[A-Za-z0-9_.-]+", x["id"]), "invalid id"
        )
    out = {x["id"]: x for x in xs}
    check(len(xs) == len(out), "duplicate id")
    return out


def artifact(root, x):
    text(x["file"])
    p = (root / x["file"]).resolve(strict=True)
    check(
        not Path(x["file"]).is_absolute()
        and p.is_relative_to(root)
        and p.is_file()
        and p.stat().st_size > 0,
        "bad file",
    )
    with p.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    check(x["sha256"] == sha, "stale artifact")
    return sha


def inventory(directory):
    root = Path(directory).resolve()
    plan = read(root / "plan.json")
    check(plan["type"] in ("synthetic", "local-review"), "bad scope")
    for k in (
        "standard",
        "revision",
        "errata_review",
        "scope",
        "rights_record",
        "inventory_owner",
        "reviewer",
        "adjudicator",
    ):
        text(plan[k])
    check(
        len(
            {plan[k].casefold() for k in ("inventory_owner", "reviewer", "adjudicator")}
        )
        == 3,
        "role collision",
    )
    source = artifact(root, plan["source"])
    req = indexed(plan["requirements"])
    cfg = indexed(plan["configs"])
    for r in req.values():
        for k in ("locator", "topic", "obligation", "method", "kind"):
            text(r[k])
        check(r["kind"] in KINDS, "unknown test kind")
    check(
        len({(r["locator"], r["obligation"]) for r in req.values()}) == len(req),
        "duplicate requirement",
    )
    for c in cfg.values():
        for k in AXES:
            text(c[k])
    check(
        len({tuple(c[k] for k in AXES) for c in cfg.values()}) == len(cfg),
        "duplicate configuration",
    )
    matrix = {(r, c) for r in req for c in cfg}
    applicable = {}
    for cell in plan["matrix"]:
        pair = cell["req"], cell["cfg"]
        check(pair in matrix, "unexpected or duplicate cell")
        matrix.remove(pair)
        text(cell["basis"])
        check(type(cell["applies"]) == bool, "unknown applicability")
        if not cell["applies"]:
            check(cell["approved_by"] == plan["reviewer"], "unreviewed exclusion")
            continue
        kind = req[pair[0]]["kind"]
        if kind in ("min", "max"):
            text(cell["unit"])
            check(
                type(cell["limit"]) == int and cell["limit"] >= 1,
                "integer grid required",
            )
            text(cell["derivation"])
        applicable[pair] = cell
    check(not matrix and applicable, "incomplete scope or empty denominator")
    return plan, source, req, applicable


def signatures(root, pins):
    """Each Ed25519 key signs the exact file bytes. Pins come from a separate trust channel."""
    check(len(pins) == 2 and pins[0] != pins[1], "two independent pins required")
    for tag, pin in zip(("plan", "observations"), pins):
        key = root / (tag + ".pub")
        der = subprocess.check_output(
            ["openssl", "pkey", "-pubin", "-in", str(key), "-outform", "DER"]
        )
        check(
            len(der) == 44 and der[:12].hex() == "302a300506032b6570032100",
            "expected Ed25519",
        )
        check(hashlib.sha256(der).hexdigest() == pin, "untrusted signer")
        subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-rawin",
                "-pubin",
                "-inkey",
                str(key),
                "-in",
                str(root / (tag + ".json")),
                "-sigfile",
                str(root / (tag + ".sig")),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )


def review(directory, frozen, pins=()):
    root = Path(directory).resolve()
    plan, source, req, matrix = inventory(root)
    obs = read(root / "observations.json")
    if plan["type"] == "local-review" or pins:
        signatures(root, pins)
    check(frozen == digest(plan) == obs["plan_sha256"], "plan drift")
    seen = {source}
    covered = set()
    failures = []
    for record in obs["results"]:
        pair = record["req"], record["cfg"]
        check(
            pair in matrix and pair not in covered, "duplicate or out of scope result"
        )
        covered.add(pair)
        kind = req[pair[0]]["kind"]
        expected = KINDS[kind]
        witnesses = record["witnesses"]
        check(len(witnesses) == 2, "missing independent witness")
        origins = set()
        for w in witnesses:
            for k in ("origin", "version", "run_id"):
                text(w[k])
            origins.add(w["origin"].casefold())
            sha = artifact(root, w)
            check(sha not in seen, "reused evidence")
            seen.add(sha)
            evidence = read(root / w["file"])
            for k in ("origin", "version", "run_id"):
                check(evidence[k] == w[k], "witness mismatch")
            check(
                evidence["plan_sha256"] == frozen
                and (evidence["req"], evidence["cfg"]) == pair,
                "wrong target",
            )
            check(
                evidence["kind"] == kind and evidence["coverage_hit"] is True,
                "vacuous checker",
            )
            points = evidence["points"]
            check(set(points) == set(expected), "missing or extra test point")
            for name, target in expected.items():
                point = points[name]
                check(type(point["accepted"]) == bool, "invalid verdict")
                if kind in ("min", "max"):
                    actual = point["value"]
                    check(
                        point["unit"] == matrix[pair]["unit"]
                        and type(actual) == int
                        and actual
                        == matrix[pair]["limit"]
                        + {"minus": -1, "at": 0, "plus": 1}[name],
                        "wrong boundary",
                    )
                if point["accepted"] != target:
                    failures.append([*pair, w["origin"], name])
            raw = artifact(root, evidence["raw"])
            check(raw not in seen, "reused raw log")
            seen.add(raw)
        check(len(origins) == 2, "common oracle")
    missing = sorted(set(matrix) - covered)
    bad = {tuple(f[:2]) for f in failures}
    passed = len(covered) - len(bad)
    return dict(
        scope=plan["scope"],
        type=plan["type"],
        plan_sha256=frozen,
        applicable_cells=len(matrix),
        excluded_cells=len(plan["matrix"]) - len(matrix),
        executed_cells=len(covered),
        passed_cells=passed,
        missing=missing,
        failures=failures,
        declared_scope_replay_complete=(passed == len(matrix)),
        signatures_checked=bool(pins),
        independence_verified=False,
        jedec_certified=False,
        eligible_for_benchmark_gold=False,
        production_authorized=False,
    )


def demo(path):
    """Exercise the file format, including both directions of a time limit."""
    root = Path(path)
    root.mkdir(parents=True, exist_ok=False)

    def store(filename, obj):
        p = root / filename
        save(p, obj)
        return {"file": filename, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}

    plan = dict(
        type="synthetic",
        standard="DEMO",
        revision="1",
        errata_review="demo-only",
        scope="synthetic only",
        rights_record="original demo",
        inventory_owner="A",
        reviewer="B",
        adjudicator="C",
        source=store("synthetic.json", {"minimum": 7, "maximum": 11}),
        requirements=[],
        configs=[dict(id="C", **{k: "demo" for k in AXES})],
        matrix=[],
    )
    for kind, limit in [("min", 7), ("max", 11)]:
        plan["requirements"].append(
            dict(
                id=kind,
                locator=kind,
                topic="clock",
                obligation=kind,
                method="demo",
                kind=kind,
            )
        )
        plan["matrix"].append(
            dict(
                req=kind,
                cfg="C",
                applies=True,
                basis="defined",
                limit=limit,
                unit="tick",
                derivation="exact integer",
            )
        )
    store("plan.json", plan)
    frozen = digest(plan)
    results = []
    for cell in plan["matrix"]:
        kind = cell["req"]
        wits = []
        for name in ("fixture1", "fixture2"):
            base = kind + "-" + name
            meta = dict(origin=name, version="1", run_id=base)
            pts = {
                k: dict(value=cell["limit"] + i - 1, unit="tick", accepted=v)
                for i, (k, v) in enumerate(KINDS[kind].items())
            }
            raw = store(base + ".log", dict(**meta, obs=pts))
            ev = store(
                base + ".json",
                dict(
                    **meta,
                    raw=raw,
                    plan_sha256=frozen,
                    req=kind,
                    cfg="C",
                    kind=kind,
                    coverage_hit=True,
                    points=pts,
                ),
            )
            wits.append(dict(**meta, **ev))
        results.append(dict(req=kind, cfg="C", witnesses=wits))
    store("observations.json", dict(plan_sha256=frozen, results=results))
    return review(root, frozen)

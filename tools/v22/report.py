"""Recompute only local evidence. Do not ingest a user's external reference here."""

from pathlib import Path

from v19 import entry, field
from v19 import score as judge
from v20.source import digest, load, need, save, seal
from v21 import audit, evidence, score
from v21.plan import SLOTS

from . import assessment, gdpx

OUT = Path("results/v22")
DATA = gdpx.DATA


def historical():
    """Partition the v21 primary delivery denominator, keeping timeouts as failures."""
    attempts = audit.records("attempts")
    index = load(audit.DATA / "index.json")
    saved = load(audit.OUT / "summary.json")["rounds"]["primary"]
    need(
        [(r["mode"], r["slot"], r["job"]) for r in attempts]
        == list(evidence.template())
    )
    out = {}
    for lane in ("theory", "engineering"):
        rows = entry.selection(lane, "challenge")
        pairs = judge.bundles(rows)
        studies = {}
        for slot in SLOTS:
            answers, seen, excluded = {}, set(), set()
            for r in attempts:
                job = r["job"]
                if (r["mode"], r["slot"]) != ("primary", slot) or not job.startswith(
                    lane + "-"
                ):
                    continue
                ids = index[job]
                need(len(set(ids)) == len(ids) and not seen.intersection(ids))
                seen.update(ids)
                answers.update(evidence.verify_row(r, ids))
                if r["status"] in (
                    "unaccepted",
                    "unsent",
                    "transport",
                    "invalid_session",
                ):
                    excluded.update(ids)
            need(seen == {r["id"] for r in rows})
            eligible = {
                a["pair"]
                for a, b in pairs
                if not excluded.intersection([a["id"], b["id"]])
            }
            _, valid, correct = score.specialist(lane, answers)
            need(correct <= valid <= eligible)
            studies[slot] = eligible, valid, correct
        common = set.intersection(*(s[0] for s in studies.values()))
        valid = set.intersection(*(s[1] for s in studies.values()))
        for selected, key in [(common, "delivery"), (valid, "common")]:
            original = saved[lane][key]
            need(
                len(selected) == original["n"]
                and seal(sorted(selected)) == original["ids"]
            )
            need(
                {
                    s: len(selected & x[2]) if selected else None
                    for s, x in studies.items()
                }
                == original["passed"]
            )
        for kind in sorted({r["x"]["kind"] for r in rows}):
            ids = {r["pair"] for r in rows if r["x"]["kind"] == kind}
            keep = ids & common
            out[kind] = {
                "lane": lane,
                "planned": len(ids),
                "evaluable": len(keep),
                "evaluable_sha256": seal(sorted(keep)),
                "complete": {
                    s: len(keep & x[2]) if keep else None for s, x in studies.items()
                },
                "valid_all": len(ids & valid),
                "complete_on_valid_all": {
                    s: len(ids & valid & x[2]) if ids & valid else None
                    for s, x in studies.items()
                },
            }
    return out


def build():
    layers = assessment.catalog()
    primary = historical()
    a20 = load("results/v20/summary.json")
    a21 = load("results/v21/summary.json")
    original = a20["layers"]["public"]
    controls = a20["controls"]["by_source"]
    for layer in assessment.LOCAL:
        group = layers[layer]
        pairs = assessment.groups(layer)
        group["local_pairs"] = len(pairs)
        group["historical_primary"] = {k: primary.pop(k) for k in group["kinds"]}
        group["forms"] = {side: assessment.packet(layer, side)["pin"] for side in "AB"}
        need(
            sum(m["planned"] for m in group["historical_primary"].values())
            == len(pairs)
        )
    need(not primary)
    layers["L1"]["gdpx"] = gdpx.reference()
    layers["L1"]["public_controls"] = {
        "primary_records": a20["coverage"]["primary_records"],
        "silicon_paired": controls["silicon/silicon"]["paired"],
        **{
            k: original[k]
            for k in (
                "silicon",
                "cvdp_candidate",
                "chipagents_verified",
                "overlapping_cvdp_ids",
            )
        },
    }
    layers["L2"]["constructors"] = original["drambench"]
    layers["L2"]["historical_extended_first"] = {
        s: {k: m[k] for k in ("n", "submitted", "exact", "false_allow")}
        for s, m in a21["rounds"]["extended"]["first-all"]["models"].items()
    }
    layers["L3"]["product_calibrated"] = False
    pending = field.status()
    need(pending == a20["field"] == load("results/v19/field.json"))
    need(
        pending["enterprise"] == "pending"
        and pending["scores"] is None
        and pending["production_authority"] is False
        and a21["production_allowed"] is False
    )
    layers["L4"]["field"] = pending
    return {
        "version": "0.22.0",
        "layers": layers,
        "historical_models": a21["models"],
        "source_rows": len(assessment.sources()),
        "new_model_calls": 0,
        "aggregate_score": None,
        "rankable": False,
        "production_allowed": False,
        "jedec_coverage": None,
    }


def controls():
    checks = {}
    for layer in assessment.LOCAL:
        forms = [assessment.packet(layer, side) for side in "AB"]
        pins = [form["pin"] for form in forms]
        a, b = [{r["id"] for r in form["cases"]} for form in forms]
        rows = assessment.groups(layer)
        need(not a & b and len(a) == len(b) == len(rows))
        need(all((r["id"] in a) != (s["id"] in a) for r, s in rows))
        answers = {r["id"]: r["y"] for pair in rows for r in pair}
        need(a | b == answers.keys())
        checks[layer] = {}
        for kind, payload in [
            ("reference", answers),
            ("boolean_only", {k: y[:1] for k, y in answers.items()}),
            ("one_side", {k: answers[k] for k in a}),
            ("empty", {}),
        ]:
            metrics = assessment.evaluate(layer, payload, *pins)["metrics"]
            n = sum(m["complete"] for m in metrics.values())
            need(n == (len(rows) if kind == "reference" else 0))
            checks[layer][kind] = n
    return checks


def manifest():
    paths = [
        *DATA.glob("*.json"),
        *Path("tools/v22").glob("*.py"),
        Path("tests/test_v22.py"),
        Path("results/v19/manifest.json"),
        Path("results/v20/manifest.json"),
        Path("results/v21/manifest.json"),
        OUT / "summary.json",
        OUT / "controls.json",
    ]
    return {str(p): digest(p.read_bytes()) for p in sorted(paths)}


def publish():
    # No external inputs or user-supplied directories are accepted.
    save(OUT / "summary.json", build(), replace=True)
    save(OUT / "controls.json", controls(), replace=True)
    save(OUT / "manifest.json", manifest(), replace=True)


def verify():
    from v19 import evidence as v19
    from v20 import audit as v20

    need(manifest() == load(OUT / "manifest.json"), "v22 artifact mismatch")
    for check in (v19.verify, v20.verify, audit.check):
        check()
    need(seal(build()) == seal(load(OUT / "summary.json")), "summary drift")
    actual = controls()
    need(seal(actual) == seal(load(OUT / "controls.json")), "control drift")
    return {
        "controls": actual,
        "gdpx_native_runs": 0,
        "enterprise": "pending",
        "verified": ["v19", "v20", "v21", "v22"],
    }

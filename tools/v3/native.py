"""External result readers. Missing evidence and partial runs never become zeros."""

import json, sys, tempfile, re
from pathlib import Path
import box
from v3.sources import ROOT, LOCK


def index(name):
    return json.loads(Path("data/v3/index.json").read_text())[name]


def unique(rows, key):
    d = {r[key]: r for r in rows}
    if len(d) != len(rows):
        raise ValueError("duplicate task")
    return d


def external_schema(suite):
    """Freeze the denominator, metric and revision independently of report totals."""
    specs = {
        "siliconbench": ("siliconbench", 94, "v1.0", "pass"),
        "semiconductor_agent": (
            "semiconductor_agent",
            197,
            LOCK["groups"]["midata"]["revision"][:12],
            "pass",
        ),
        "iclayout": (
            "iclayout",
            92,
            LOCK["groups"]["icdata"]["revision"][:12],
            "quality/100",
        ),
        "iclayout_core": (
            "iclayout",
            21,
            LOCK["groups"]["icdata"]["revision"][:12],
            "quality/100",
        ),
    }
    if suite not in specs:
        raise ValueError("unknown external suite")
    source, n, revision, metric = specs[suite]
    cases = [x for x in index(source) if suite != "iclayout_core" or x["core"]]
    if len(cases) != n:
        raise ValueError("external index size changed")
    return unique(cases, "id").keys(), revision, metric


def external(name, version, items, metric="pass", reasons=None):
    ids, revision, measure = external_schema(name)
    if items.keys() != ids or metric != measure or version != revision:
        raise ValueError("external report does not match pinned registry")
    n = len(items)
    observed = sum(x is not None for x in items.values())
    if not n or any(
        x is not None
        and (
            type(x) not in (int, float)
            or not 0 <= x <= 1
            or (metric == "pass" and x not in (0, 1))
        )
        for x in items.values()
    ):
        raise ValueError("invalid rewards")
    return dict(
        suite=name,
        revision=version,
        metric=metric,
        total=n,
        observed=observed,
        mean_fraction=sum(items.values()) / n if n == observed else None,
        rewards=items,
        incomplete=reasons or {},
        evidence="external-import",
    )


def _count(value, expected):
    return type(value) == int and value == expected


def _check_rate(raw, field, passed, total):
    if field in raw:
        v = raw[field]
        if type(v) not in (int, float) or v != round(100 * passed / max(total, 1), 2):
            raise ValueError("inconsistent upstream rate")


def _seed_id(result):
    # Some native v1.0 graders encode seed only in the final text, e.g. case_0013.
    # The wrapper attaches an explicit integer from result_seed_N.json when available.
    ids = set()
    if "seed" in result:
        if type(result["seed"]) != int:
            raise ValueError("invalid seed type")
        ids.add(result["seed"])
    for field in ("detail", "message", "reason"):
        value = result.get(field)
        if type(value) == str:
            ids.update(int(n) for n in re.findall(r"\bseed\s*[=:]\s*([0-9]+)\b", value))
    if len(ids) > 1:
        raise ValueError("conflicting seed identities")
    return next(iter(ids), None)


def si_results(raw):
    if raw.get("mode") != "candidate":
        raise ValueError("candidate reports only")
    lookup = unique(index("siliconbench"), "id")
    rows = unique(raw["results"], "task_id")
    if rows.keys() - lookup.keys() or not _count(raw.get("total_tasks"), len(rows)):
        raise ValueError("task mismatch")
    rewards = dict.fromkeys(lookup)
    reasons = {}
    errors = ("ERROR", "TIMEOUT")
    for k, r in rows.items():
        if r.get("mode", "candidate") != "candidate":
            raise ValueError("mixed evaluation modes")
        seeds = r.get("seed_results", [])
        if type(seeds) != list or any(type(x) != dict for x in seeds):
            raise ValueError("invalid seed results")
        if any(
            x.get("verdict") in errors or x.get("stage") == "grader_error"
            for x in [r, *seeds]
        ):
            reasons[k] = "requires review"
            continue
        reward = r.get("reward")
        score = r.get("score", reward)
        if (
            type(reward) not in (int, float)
            or type(score) not in (int, float)
            or reward != score
            or (r["verdict"], reward) not in (("FAIL", 0), ("PASS", 1))
            or any(x.get("verdict") not in ("FAIL", "PASS") for x in seeds)
        ):
            raise ValueError("contradictory verdict " + k)
        expected = lookup[k]["seeds"]
        if reward:
            if len(seeds) != len(expected) or any(
                x["verdict"] != "PASS" for x in seeds
            ):
                raise ValueError("missing seed evidence " + k)
        elif not seeds:
            if r.get("stage") == "policy" and r.get("policy_violations"):
                rewards[k] = 0
            else:
                reasons[k] = "missing grader evidence"
            continue
        elif seeds[-1]["verdict"] != "FAIL" or any(
            x["verdict"] != "PASS" for x in seeds[:-1]
        ):
            raise ValueError("inconsistent early-stop verdict " + k)
        ids = [_seed_id(x) for x in seeds]
        if len(ids) > len(expected) or any(
            actual is not None and actual != want for actual, want in zip(ids, expected)
        ):
            raise ValueError("unexpected, duplicate or out-of-order seed " + k)
        if None in ids:
            # This pinned case screens and compiles before the first seed is used.
            # A proven static rejection is a failure even without a simulation log.
            if (
                k == "case_0013"
                and reward == 0
                and len(seeds) == 1
                and r.get("stage") in ("compile", "structural", "anti_hack")
                and seeds[0].get("stage") == r["stage"]
                and seeds[0].get("detail")
            ):
                rewards[k] = 0
            else:
                reasons[k] = "verify seed identity from original log filenames"
            continue
        rewards[k] = int(reward)
    count = sum(r.get("reward") == 1 for r in rows.values())
    if "passed_tasks" in raw and not _count(raw["passed_tasks"], count):
        raise ValueError("inconsistent upstream count")
    _check_rate(raw, "pass_rate_pct", count, len(rows))
    return external("siliconbench", "v1.0", rewards, reasons=reasons)


def mi_results(raw):
    lookup = unique(index("semiconductor_agent"), "id")
    if raw.get("benchmark") != "Semiconductor Agent" or not _count(
        raw.get("tasks"), len(lookup)
    ):
        raise ValueError("wrong benchmark or denominator")
    rows = unique(raw["results"], "case_id")
    if rows.keys() - lookup.keys():
        raise ValueError("unknown task")
    rewards = dict.fromkeys(lookup)
    reasons = {}
    for k, r in rows.items():
        if r["task_id"] != lookup[k]["task_id"]:
            raise ValueError(k)
        if r["status"] == "verification_error":
            if r.get("outcome") is not None:
                raise ValueError("verification error with an outcome")
            reasons[k] = "retry verifier"
            continue
        if (r["status"], r["outcome"]) not in (
            ("verified", "pass"),
            ("verified", "fail"),
            ("not_verifiable", "fail"),
        ):
            raise ValueError(k)
        rewards[k] = int(r["outcome"] == "pass")
    for name, count in {
        "pass": sum(x == 1 for x in rewards.values()),
        "fail": sum(x == 0 for x in rewards.values()),
        "unverified": len(lookup) - len(rows),
        "verification_error": len(reasons),
    }.items():
        if not _count(raw.get(name), count):
            raise ValueError(name)
    _check_rate(raw, "pass_rate", raw["pass"], len(lookup))
    out = external("semiconductor_agent", "627d2d344240", rewards, reasons=reasons)
    out["verifier"] = "not attested in summary"
    return out


def ic_results(reports, core=False):
    sys.path.insert(0, str((ROOT / "ic").resolve()))
    from benchmarking.tasks.contract import load_task
    from benchmarking.evaluation.scoring import verified_score

    cases = [r for r in index("iclayout") if not core or r["core"]]
    lookup = unique(cases, "task_sha256")
    rows = unique(reports, "task_sha256")
    if rows.keys() - lookup.keys():
        raise ValueError("unknown case digest")
    rewards = {r["id"]: None for r in cases}
    reasons = {}
    for h, report in rows.items():
        row = lookup[h]
        t = load_task((ROOT / "icdata" / row["case"]).resolve())
        if t.digest != h:
            raise ValueError("task differs")
        result = verified_score(t.evaluation, report)
        val = (result or {}).get("value")
        if val is None:
            reasons[row["id"]] = "measurement missing"
            continue
        if type(val) not in (int, float) or not 0 <= val <= 100:
            raise ValueError("invalid IC quality")
        rewards[row["id"]] = val / 100
    return external(
        "iclayout_core" if core else "iclayout",
        "f4eaa1dbae74",
        rewards,
        "quality/100",
        reasons,
    )


def ic_smoke():
    """Use the public SPICE input, exercise native rejection/unknown logic independently."""
    sys.path.insert(0, str((ROOT / "ic").resolve()))
    from benchmarking.tasks.contract import load_task
    from benchmarking.evaluation.scoring import score_layout
    from benchmarking.evaluation.contracts import GATES

    r = next(
        x
        for x in index("iclayout")
        if x["id"].endswith(".NAND2_X1") and x["pdk"] == "freepdk45"
    )
    path = (ROOT / "icdata" / r["case"]).resolve()
    t = load_task(path)
    plan = t.evaluation
    job = next(j for j in plan.jobs if j.gate in GATES)
    bad = score_layout(plan, {job.id: {"status": "failed"}})
    missing = score_layout(plan, {})
    report = dict(task_sha256=t.digest, jobs={job.id: {"status": "failed"}}, score=bad)
    if ic_results([report])["rewards"][r["id"]] != 0 or missing["value"] is not None:
        raise ValueError("invalid native control")
    model = ROOT / "pdk/freepdk45/libs.tech/ngspice/tran_models/models_nom"
    values = []
    with tempfile.TemporaryDirectory() as d:
        for a, b in [(0, 0), (0, 1), (1, 0), (1, 1)]:
            Path(d, "test.cir").write_text(f"""FreePDK45 NAND2 DC diagnostic
.include /models/NMOS_VTL.inc
.include /models/PMOS_VTL.inc
.include /device.spice
VDD vdd 0 1.1
VA a 0 {a * 1.1}
VB b 0 {b * 1.1}
X1 a b z vdd 0 NAND2_X1
.control
op
print v(z)
quit
.endc
.end
""")
            out = box.run(
                ["ngspice", "-n", "-b", "test.cir"],
                d,
                mounts=[
                    (model, "/models"),
                    (path.parent / "materials/circuit.spice", "/device.spice"),
                ],
            )
            match = re.search(r"v\(z\)\s*=\s*([0-9e.E+-]+)", out.stdout)
            if out.returncode or not match:
                raise RuntimeError((out.stderr[:350], out.stdout[-250:]))
            v = float(match[1])
            values.append(v)
            if not (v < 0.22 if a and b else v > 0.88):
                raise RuntimeError(v)
    return dict(
        case=r["id"],
        volts=values,
        failed_gate=bad["value"],
        missing=missing["value"],
        scope="controls_only",
        model_score=None,
    )

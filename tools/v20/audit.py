"""Offline evidence reconstruction. Raw submissions and datasets remain local."""

import json
import re
from collections import Counter, defaultdict

from v19 import field

from . import boundary, panel, receipt, runner, twins
from .source import (
    DATA,
    MODELS,
    OUT,
    ROOT,
    TOTALS,
    WORK,
    cv,
    dram,
    load,
    need,
    save,
    seal,
    unique,
)


def index():
    rows = load(DATA / "catalog.json")
    idx = {r["id"]: r for r in rows}
    need(len(idx) == len(rows) and Counter(k.partition("/")[0] for k in idx) == TOTALS)
    return {k: r for k, r in idx.items() if not k.startswith("extension/")}


def overlap(idx):
    a, b = [
        {
            k.split("/", 1)[1]: r
            for k, r in idx.items()
            if k.startswith(p + "/") and r["kind"] == "code"
        }
        for p in ("cvdp", "verified")
    ]
    need(a.keys() == b.keys() and len(a) == 394)
    return {
        "common_ids": len(a),
        **{
            "different_" + c: sum(a[k][c] != b[k][c] for k in a)
            for c in ["record", "harness", "input_hash"]
        },
    }


def sig(x):
    return isinstance(x, str) and re.fullmatch("[a-f0-9]{64}", x) is not None


def lex(r, meta):
    need(r["category"] == int(meta["category"][3:]) and r["metric"] == "BLEU-2")
    need(
        r["mode"]
        == ("lexical" if r["category"] in (6, 8) else "lexical_only_no_llm_judge")
    )
    for k in ("value", "rouge2"):
        need(type(r[k]) in (float, int) and 0 <= r[k] <= 1)
    need(r["dual_pass"] is (r["value"] > 0.4 and r["rouge2"] > 0.4))


def control_summary(rows, idx):
    groups = defaultdict(Counter)
    seen = set()
    review = defaultdict(list)
    for r in rows:
        key = r["id"]
        meta = idx[key]
        kind = meta["kind"]
        need(key not in seen, "duplicate control")
        seen.add(key)
        g = key.partition("/")[0] + "/" + kind
        stat = groups[g]
        stat["total"] += 1
        status = r["status"]
        need(
            r["control"]
            == {
                "silicon": "paired",
                "qa": "identity",
                "heavy": "starter",
                "code": "starter",
            }.get(kind, "reference")
        )
        if kind == "silicon":
            a, b = r["oracle"], r["starter"]
            for z in (a, b):
                need(type(z["passed"]) == bool and sig(z["receipt"]))
            for obj in (a, b):
                need(
                    obj["verdict"] in ("PASS", "FAIL", "TIMEOUT")
                    and obj["passed"] == (obj["verdict"] == "PASS")
                )
                need(
                    type(obj["seed_reports"]) == int
                    and 0 <= obj["seed_reports"] <= len(meta["seeds"])
                )
                ids = obj["seed_ids"]
                need(
                    type(ids) == list
                    and len(ids) == obj["seed_reports"]
                    and all(
                        n is None or (type(n) == int and n == meta["seeds"][j])
                        for j, n in enumerate(ids)
                    )
                )
                if obj["passed"]:
                    need(obj["seed_reports"] == len(meta["seeds"]))
                    stat["pass_seed_ids_bound"] += sum(n is not None for n in ids)
                    stat["pass_seed_ids_unreported"] += ids.count(None)
            stat["oracle_pass"] += a["passed"]
            stat["starter_pass"] += b["passed"]
            if "isolated" in r:
                z = r["isolated"]
                need(
                    z["status"] == "verdict"
                    and type(z["passed"]) == bool
                    and sig(z["log_hash"])
                )
                stat["isolated_attempted"] += 1
                stat["isolated_passed"] += z["passed"]
                if not z["passed"]:
                    review["isolation"].append(key)
            need(status == ("paired" if runner.qualified(a, b) else "review"))
            if status == "review":
                review["silicon"].append(key)
        elif kind == "qa":
            lex(r, meta)
            need(
                status == "metric"
                and r["dual_pass"]
                and r["value"] == 1
                and r["empty_value"] == 0
            )
            stat[r["mode"]] += 1
        else:
            if status == "timeout":
                ext = r["longer_control"]
                need(
                    ext["seconds_limit"] == 360
                    and ext["status"] in ("verdict", "timeout", "environment_error")
                )
                if ext["status"] == "verdict":
                    need(type(ext["passed"]) == bool and sig(ext["log_hash"]))
                stat["longer_" + ext["status"]] += 1
            if kind == "code":
                need(r["answers_preflight"] is True)
                stat["parser_accepted"] += 1
            if kind in ("rtllm", "chipbench"):
                need(status == "verdict" and r["passed"] is True)
            if kind == "chipbench":
                need(r["upstream_code"] == ".")
            if status == "verdict":
                need(type(r.get("passed")) == bool and sig(r["log_hash"]))
                stat[r["control"] + "_pass"] += r["passed"]
                if r["control"] == "starter" and r["passed"]:
                    review["starter_pass"].append(key)
            else:
                need(
                    status
                    in (
                        "timeout",
                        "environment_error",
                        "native_compose_required",
                        "verifier_error",
                        "error",
                        "missing_command_receipt",
                        "process_signal",
                        "repository_unsupported",
                    )
                    and r.get("passed") is None
                )
                review[status].append(key)
            need(("unsupported" in meta) == (status == "native_compose_required"))
            if status in ("native_compose_required", "repository_unsupported"):
                z = r["diagnostic"]
                need(
                    z["status"]
                    in (
                        "verdict",
                        "environment_error",
                        "timeout",
                        "missing_command_receipt",
                        "verifier_error",
                    )
                )
                if status == "repository_unsupported":
                    need(meta["repo"] == "cvdp_agentic_heavy_cva6_riscv_core")
                stat["supplementary_" + z["status"]] += 1
                if z["status"] == "verdict":
                    need(
                        z["mode"]
                        == (
                            "host_unpopulated_gitlinks"
                            if status == "repository_unsupported"
                            else "host_compose_diagnostic"
                        )
                        and sig(z["log_hash"])
                        and sig(z["plan"])
                    )
                    need(
                        len(z["service_exits"]) == (2 if kind == "code" else 1)
                        and all(type(code) == int for code in z["service_exits"])
                    )
                    need(z["passed"] is all(code == 0 for code in z["service_exits"]))
                    stat["local_diagnostic"] += 1
                    stat["local_starter_pass"] += z["passed"]
                    if z["passed"]:
                        review["local_starter_pass"].append(key)
        stat[status] += 1
    need(seen == idx.keys(), "incomplete control coverage")
    return {
        "by_source": dict(groups),
        "review": {k: sorted(v) for k, v in review.items()},
        "covered_records": len(seen),
        "model_score": None,
    }


def model_summary(rows, idx):
    grouped = defaultdict(list)
    seen = set()
    smoke = []
    for r in rows:
        key = r["id"]
        m = r["model"]
        meta = idx[key]
        need(
            m in MODELS and (m, key) not in seen and r["input"] == meta["input_hash"],
            "duplicate or wrong input",
        )
        seen.add((m, key))
        if r.get("independent_smoke"):
            need(
                key == panel.protocol()["pilot"][0]
                and r["tokens"] is None
                and r["seconds"] is None
                and sig(r["answer"])
                and sig(r["log_hash"])
                and r["status"] == "verdict"
                and type(r["passed"]) == bool
            )
            smoke.append({"model": m, "id": key, "passed": r["passed"]})
            continue
        need(sig(r["receipt"]) and sig(r["prompt"]) and type(r["submitted"]) == bool)
        if r["submitted"]:
            need(sig(r["response"]) and sig(r["answer"]))
        if r["status"] == "metric":
            lex(r, meta)
        if r["status"] == "verdict":
            need(meta["kind"] != "qa" and sig(r["log_hash"]))
        if r["status"] not in ("verdict", "metric"):
            need(r.get("passed") is None)
        grouped[lane(key, meta)].append(r)
    out = {}
    for name in (
        "silicon",
        "cvdp/code",
        "verified/code",
        "verified/heavy",
        "chipbench",
        "rtllm",
        "qa-lexical",
        "qa-other",
    ):
        keys = [
            k
            for k, r in idx.items()
            if lane(k, r) == name and k != panel.protocol()["pilot"][0]
        ]
        group = grouped[name]
        table = receipt.panel_table(keys, group)
        for m, sub in table["by_model"].items():
            by = [r for r in group if r["model"] == m]
            sub["statuses"] = dict(Counter(x["status"] for x in by))
            valid = [x for x in by if x["status"] == "metric"]
            if valid:
                sub["lexical_both_over_040"] = sum(x["dual_pass"] for x in valid)
                sub["mean_rouge2"] = round(
                    sum(x["rouge2"] for x in valid) / len(valid), 6
                )
            if name == "chipbench" and by:
                families = defaultdict(list)
                for item in by:
                    families[item["id"].split("/")[-1]].append(item)
                complete = {
                    k: v
                    for k, v in families.items()
                    if len(v) == sum(x.split("/")[-1] == k for x in keys)
                    and all(row["status"] == "verdict" for row in v)
                }
                sub["name_groups"] = {
                    "observed": len(families),
                    "fully_decided": len(complete),
                    "all_passed": sum(
                        all(row["passed"] for row in v) for v in complete.values()
                    ),
                    "mixed": sum(
                        len({row["passed"] for row in v}) > 1 for v in complete.values()
                    ),
                }
        out[name] = table
    return {"lanes": out, "smoke": smoke, "ranking": None}


def lane(key, meta):
    k = meta["kind"]
    if k == "qa":
        return "qa-lexical" if meta["category"] in ("cid006", "cid008") else "qa-other"
    if k in ("code", "heavy"):
        return key.split("/")[0] + "/" + k
    return k


def cross_summary(rows, models, idx):
    answers = {
        r["id"]: r["answer"]
        for r in models
        if r["model"] == MODELS[0] and r["submitted"]
    }
    groups = ("cvdp", "verified")
    result = {g: {} for g in groups}
    for r in rows:
        a, b = r["source"], r["verifier"]
        need(a in groups and b in groups and b not in result[a])
        need(
            r["answer"] == answers[a + "/" + cv.TASK]
            and r["harness"] == idx[b + "/" + cv.TASK]["harness"]
        )
        need(
            r["status"] == "verdict"
            and sig(r["log_hash"])
            and type(r["passed"]) == bool
        )
        result[a][b] = r["passed"]
    need(len(rows) == 4)
    return result


def rescore(name, raw):
    need(
        raw["model"] == MODELS[0]
        and raw["calls"] == 1
        and raw["protocol"] == seal(panel.protocol())
    )
    need(sig(raw["prompt"]) and sig(raw["response"]))
    if raw["status"] != "ok":
        need("predictions" not in raw and "outcome" not in raw)
        return {"status": raw["status"]}
    need(
        type(raw["tokens"]) == int
        and 0 < raw["tokens"] <= 64000
        and 0 <= raw["seconds"] <= 240
    )
    if name == "timing":
        out = runner.trace_grade(raw["predictions"], runner.timing()[0]["pin"])
    else:
        out = boundary.grade(raw["predictions"], load(DATA / "boundaries.json")["pin"])
    need(out == raw["outcome"])
    return out


def lines(path):
    return [
        json.loads(line, object_pairs_hook=unique)
        for line in path.read_text().splitlines()
    ]


def paired_sensitivity(rows):
    """No distributional assumptions. Each unknown pair contributes between -1 and +1."""
    groups = defaultdict(list)
    known = delta = 0
    for row in rows:
        a, b = row["cvdp"], row["verified"]
        label = re.fullmatch(r"cvdp/cvdp_(?:copilot|agentic)_(.+)_\d{4}", a["id"])
        need(label is not None)
        name = label[1].casefold()
        if a["status"] == b["status"] == "verdict":
            known += 1
            v = int(b["passed"]) - int(a["passed"])
            delta += v
        else:
            v = None
        groups[name].append(v)
    n = len(rows)
    need(n > 0)
    missing = n - known
    return {
        "design_name_groups": len(groups),
        "multiple_variants": sum(len(x) > 1 for x in groups.values()),
        "fully_decided_groups": sum(None not in x for x in groups.values()),
        "groups_with_observed_disagreement": sum(any(x) for x in groups.values()),
        "known_pairs": known,
        "paired_delta_pp": round(100 * delta / known, 4) if known else None,
        "missing_pairs": missing,
        "planned_delta_pp_extremes": [
            round(100 * (delta + z) / n, 4) for z in [-missing, missing]
        ],
        "contrast": "Verified minus NVIDIA, percentage points; missing outcomes set adversarially, not a confidence interval",
    }


def twin_summary(rows, idx, reference, omit):
    """A single answer is the experimental unit for both harness verdicts."""
    locked = load(twins.LOCK)
    need(len(locked) == len(set(locked.values())) == 224)
    possible = {
        k
        for k in idx
        if k.startswith("cvdp/")
        and idx[k]["kind"] == "code"
        and idx[k]["input_hash"] == idx[twins.other(k)]["input_hash"]
        and all(
            j not in omit
            and reference[j]["control"] == "starter"
            and reference[j]["status"] == "verdict"
            and reference[j]["passed"] is False
            for j in (k, twins.other(k))
        )
    }
    need(set(locked) == possible)
    need(len(rows) == len(locked), "missing twin attempt or status")
    seen = set()
    tickets = set()
    outcomes = Counter()
    by_kind = defaultdict(Counter)
    errors = Counter()
    changed = Counter()
    examples = []
    repeat = Counter()
    budget = panel.protocol()["budget"]
    for r in rows:
        k = r["cvdp"]["id"]
        v = twins.other(k)
        need(k in locked and k not in seen and r["verified"]["id"] == v)
        seen.add(k)
        need(
            r["input"] == idx[k]["input_hash"] == idx[v]["input_hash"]
            and r["prompt"] == locked[k]
            and sig(r["prompt"])
            and r["protocol"] == seal(panel.protocol())
            and r["model"] == MODELS[0]
        )
        required = {
            "cvdp",
            "verified",
            "input",
            "model",
            "submitted",
            "protocol",
            "prompt",
        }
        need(type(r["submitted"]) == bool)
        a, b = r["cvdp"], r["verified"]
        for rr, key in [(a, k), (b, v)]:
            need(
                rr["harness"] == idx[key]["harness"]
                and {"id", "harness", "status"}
                <= rr.keys()
                <= {"id", "harness", "status", "passed", "log_hash"}
            )
            if rr["status"] == "verdict":
                need(
                    sig(rr["log_hash"])
                    and type(rr["passed"]) == bool
                    and r["submitted"]
                )
            else:
                need(rr.get("passed") is None)
                if "log_hash" in rr:
                    need(sig(rr["log_hash"]))
        state = a["status"]
        if state != "unrequested":
            required.add("receipt")
            need(sig(r["receipt"]) and r["receipt"] not in tickets)
            tickets.add(r["receipt"])
            if state != "incomplete":
                required.update(["response", "seconds", "tokens"])
                need(
                    sig(r["response"])
                    and type(r["seconds"]) in (int, float)
                    and r["seconds"] >= 0
                )
        if not r["submitted"]:
            need(
                state
                in (
                    "incomplete",
                    "unrequested",
                    "over_budget",
                    "timeout",
                    "invalid_session",
                )
                and b["status"] == "no_valid_submission"
            )
            errors[state] += 1
        else:
            required.add("answer")
            need(
                sig(r["answer"])
                and type(r["tokens"]) == int
                and 0 < r["tokens"] <= budget["tokens"]
                and 0 <= r["seconds"] <= budget["seconds"]
            )
            for rr in (a, b):
                need(
                    rr["status"]
                    in {
                        "verdict",
                        "invalid_output",
                        "timeout",
                        "process_signal",
                        "verifier_error",
                        "environment_error",
                        "missing_command_receipt",
                        "isolation_unavailable",
                        "no_isolation",
                    }
                )
            if a["status"] == b["status"] == "verdict":
                z = {
                    (True, True): "both_pass",
                    (False, False): "both_fail",
                    (True, False): "cvdp_only",
                    (False, True): "verified_only",
                }[a["passed"], b["passed"]]
                outcomes[z] += 1
                by_kind[idx[k]["split"]][z] += 1
                changed[
                    "different_harness"
                    if a["harness"] != b["harness"]
                    else "same_harness"
                ] += 1
                if a["passed"] != b["passed"]:
                    examples.append(k)
                    required.add("repeat")
                    need("repeat" in r)
                    check = r["repeat"]
                    need(
                        check.keys()
                        == {"answer", "initial", "order", "cvdp", "verified"}
                        and check["answer"] == r["answer"]
                        and check["initial"]
                        == seal({s: u for s, u in r.items() if s != "repeat"})
                        and check["order"] == ["verified", "cvdp"]
                    )
                    for group in check["order"]:
                        again = check[group]
                        need(
                            "status" in again
                            and again.keys() <= {"status", "passed", "log_hash"}
                        )
                        if again["status"] == "verdict":
                            need(
                                type(again["passed"]) == bool and sig(again["log_hash"])
                            )
                        else:
                            need(
                                again["status"]
                                in (
                                    "verifier_error",
                                    "environment_error",
                                    "timeout",
                                    "process_signal",
                                    "missing_command_receipt",
                                    "no_isolation",
                                    "isolation_unavailable",
                                )
                                and again.get("passed") is None
                            )
                    if not all(check[g]["status"] == "verdict" for g in check["order"]):
                        repeat["undecided"] += 1
                    elif all(
                        check[g]["passed"] == r[g]["passed"] for g in check["order"]
                    ):
                        repeat["reproduced"] += 1
                    else:
                        repeat["unstable"] += 1
                    if a["harness"] == b["harness"]:
                        changed["same_harness_disagreed"] += 1
            else:
                errors["undecided:" + a["status"] + "/" + b["status"]] += 1
        need(r.keys() == required, "unexpected twin receipt fields")
    n = sum(outcomes.values())
    valid = sum(x["submitted"] for x in rows)
    need(n + sum(errors.values()) == len(locked))
    return {
        "selection": "identical complete prompt and two rejected starters, excluding previous tests",
        "planned_pairs": len(locked),
        "requests": len(tickets),
        "usable_once": valid,
        "fully_decided": n,
        "both_pass": outcomes["both_pass"],
        "both_fail": outcomes["both_fail"],
        "cvdp_only": outcomes["cvdp_only"],
        "verified_only": outcomes["verified_only"],
        "cvdp_pass_paired": outcomes["cvdp_only"] + outcomes["both_pass"]
        if n
        else None,
        "verified_pass_paired": outcomes["verified_only"] + outcomes["both_pass"]
        if n
        else None,
        "changed": dict(changed),
        "discordant_ids": sorted(examples),
        "reversed_replay": dict(repeat),
        "sensitivity": paired_sensitivity(rows),
        "by_split": {k: dict(v) for k, v in by_kind.items()},
        "exceptions": dict(errors),
        "independent_model_comparison": False,
    }


def silicon_replay(rows, models):
    planned = {r["id"]: r for r in models if r["id"].startswith("silicon/")}
    need(len(planned) == len(rows) == 13 and {x["id"] for x in rows} == planned.keys())
    stable = 0
    repeated = 0
    for x in rows:
        first = planned[x["id"]]
        need(x.keys() <= {"id", "answer", "passed", "stage", "status", "log_hash"})
        need(sig(x["answer"]) and first["answer"] == x["answer"])
        if x["status"] == "verdict":
            need(type(x["passed"]) == bool and sig(x["log_hash"]))
            repeated += x["passed"]
            stable += first["passed"] == x["passed"]
        else:
            need(x.get("passed") is None)
    return {"replayed": len(rows), "passed": repeated, "unchanged_binary": stable}


def summarize(folder):
    idx = index()
    report = load(dram.REPORT)
    dram.verify(load(dram.LOCK), report)
    db = load(folder / "dram.json")
    need(
        db
        == {k: v for k, v in report.items() if k != "rows"}
        | {"replay_sha256": seal(report)}
    )
    models = lines(folder / "models.jsonl")
    probes = load(folder / "timeout-probes.json")
    need(
        len(probes) == 4
        and {r["id"] for r in probes} == set(load(DATA / "timeout-probes.json"))
    )
    model_summary(probes, idx)
    need(not {r["id"] for r in probes} & {r["id"] for r in models})
    controls = lines(folder / "controls.jsonl")
    summary = control_summary(controls, idx)
    reference = {r["id"]: r for r in controls}
    for r in models:
        ctl = reference[r["id"]]
        if r["status"] == "verdict":
            if ctl["control"] == "paired":
                need(
                    ctl["status"] == "paired" and ctl["isolated"]["passed"] is True,
                    "ineligible SiliconBench",
                )
            if ctl["control"] == "starter":
                need(
                    ctl["status"] == "verdict" and ctl["passed"] is False,
                    "no failing starter",
                )
    expected = (
        {k for k, v in idx.items() if v["kind"] in ("chipbench", "rtllm", "qa")}
        | set(panel.protocol()["pilot"])
        | set(load(DATA / "memory.json"))
        | set(load(DATA / "small-silicon.json"))
    )
    need(
        {r["id"] for r in models if r["model"] == MODELS[0]} == expected,
        "missing first attempt or altered selection",
    )
    need(len(models) == len(expected), "unverified model receipt")
    extra = twin_summary(
        lines(folder / "twins.jsonl"),
        idx,
        reference,
        {r["id"] for r in models + probes},
    )
    calls = extra["requests"]
    usable = extra["usable_once"]
    enterprise = field.status()
    need(
        enterprise["enterprise"] == "pending"
        and all(v is None for v in enterprise["arms"].values())
    )
    return {
        "layers": runner.suite(),
        "coverage": {
            "primary_records": len(idx),
            "first_attempts": len(models) + len(probes) + calls,
            "version_slots_in_attempts": len(models) + len(probes) + 2 * calls,
            "usable_with_budget": usable
            + sum(
                r["submitted"] and not r.get("independent_smoke", False)
                for r in models + probes
            ),
            "unattempted": len(idx) - len(models) - len(probes) - 2 * calls,
            "invalid": calls
            - usable
            + sum(not r["submitted"] for r in models + probes),
            "separate_smoke": sum(bool(r.get("independent_smoke")) for r in models),
            "same_budget_model_pairs": 0,
            "all_models_executed": False,
        },
        "same_input_replay": extra,
        "silicon_serial_repeat": silicon_replay(
            load(folder / "si-repeat.json"), models
        ),
        "overlap": overlap(idx),
        "controls": summary,
        "models": model_summary(models, idx),
        "timeout_diagnostic": {
            "attempted": len(probes),
            "statuses": dict(Counter(r["status"] for r in probes)),
            "passed": sum(r.get("passed") is True for r in probes),
            "included_in_model_comparison": False,
        },
        "same_answers_by_harness": cross_summary(
            load(folder / "cross.json"), models, idx
        ),
        "upstream_dram": db,
        "local_timing": {
            "shape_only": boundary.shortcut(),
            **{
                n: rescore(n, load(folder / (n + ".json"))) for n in ("timing", "first")
            },
        },
        "specialist_challenge": runner.profile_inputs(),
        "field": enterprise,
    }


def manifest(folder):
    files = [
        *sorted((ROOT / "tools/v20").glob("*.py")),
        *sorted(DATA.glob("*.json")),
        cv.LOCK,
        dram.LOCK,
        dram.REPORT,
        ROOT / "data/v3/lock.json",
        ROOT / "tools/v8/trial.py",
        ROOT / "requirements-v20.txt",
    ]
    pins = {str(f.relative_to(ROOT)): cv.sha(f) for f in files}
    for name in (
        "controls.jsonl",
        "models.jsonl",
        "twins.jsonl",
        "si-repeat.json",
        "dram.json",
        "cross.json",
        "timing.json",
        "first.json",
        "summary.json",
        "timeout-probes.json",
    ):
        pins["results/v20/" + name] = cv.sha(folder / name)
    return pins


def verify(folder=OUT):
    need(manifest(folder) == load(folder / "manifest.json"), "evidence drift")
    r = summarize(folder)
    need(seal(r) == seal(load(folder / "summary.json")), "summary differs")
    return {
        "verified": True,
        "records": r["controls"]["covered_records"],
        "rankable": False,
        "enterprise": "pending",
    }


def publish(work=WORK, folder=OUT):
    """Assemble local run files, strictly allowlisting redacted receipt fields."""
    idx = index()
    parsed = load(work / "parsed.json")
    need(parsed.keys() == {k for k, v in idx.items() if v["kind"] == "code"})
    rows = runner.check_silicon(
        load(work / "second-oracle.json"), load(work / "second-starter.json"), idx
    )
    permitted = [
        "id",
        "status",
        "passed",
        "control",
        "upstream_code",
        "log_hash",
        "value",
        "metric",
        "category",
        "mode",
        "rouge2",
        "dual_pass",
        "empty_value",
        "service_exits",
        "plan",
        "gitlinks",
    ]

    def clean(row):
        return {k: row[k] for k in permitted if k in row}

    extra = {r["id"]: clean(r) for r in lines(work / "compat.jsonl")}
    need(extra.keys() == {k for k, v in idx.items() if "unsupported" in v})
    for name in ("cv", "tb11", "text"):
        for r in lines(work / (name + ".jsonl")):
            if name == "cv" and r["control"] == "identity":
                continue
            key = r["id"]
            need(key not in rows)
            rows[key] = clean(r)
            if r["status"] == "native_compose_required" and "gitlinks" in r.get(
                "detail", ""
            ):
                rows[key]["status"] = "repository_unsupported"
            if key in extra:
                rows[key]["diagnostic"] = extra[key]
            if key in parsed:
                rows[key]["answers_preflight"] = parsed[key]
    later = lines(work / "timeouts.jsonl")
    need(
        len(later) == 6
        and {r["id"] for r in later}
        == {k for k, r in rows.items() if r["status"] == "timeout"}
    )
    for r in later:
        rows[r["id"]]["longer_control"] = clean(r) | {
            "seconds_limit": r["seconds_limit"]
        }
    gitlinks = lines(work / "gitlinks.jsonl")
    need(len(gitlinks) == len({r["id"] for r in gitlinks}) == 4)
    for r in gitlinks:
        key = r["id"]
        need(rows[key]["status"] == "repository_unsupported")
        rows[key]["diagnostic"] = clean(r)
    for name in ("deps-recheck", "deps-recheck2"):
        for r in lines(work / (name + ".jsonl")):
            k = r["id"]
            prior = rows[k]
            need(
                prior["status"] == "environment_error"
                and r["control"] == prior["control"] == "starter"
            )
            prior.setdefault("prior_environment_logs", []).append(prior["log_hash"])
            prior.update(clean(r))
    isolated = {r["id"]: r for r in lines(work / "isolated-fixed.jsonl")}
    previous = {r["id"]: r for r in lines(work / "isolated-si.jsonl")}
    rechecked = {r["id"]: r for r in lines(work / "rechecked-models.jsonl")}
    need(set(rechecked) == set(load(DATA / "small-silicon.json")))
    need(isolated.keys() == previous.keys() == set(rechecked) | {"silicon/case_0013"})
    extra_key = "silicon/case_21023"
    repeat = load(work / "single-ref-21023.json")
    rows[extra_key]["concurrent_probe"] = clean(isolated[extra_key])
    rows[extra_key]["serial_repeat"] = clean(repeat)
    need(repeat["status"] == "verdict")
    isolated[extra_key] = repeat
    special = "silicon/case_0045"
    localtmp = load(work / "localtmp-ref.json")
    need(localtmp["status"] == "verdict")
    rows[special]["cache_disabled_probe"] = clean(isolated[special])
    isolated[special] = localtmp
    if localtmp["passed"]:
        new = load(work / "localtmp-model.json")
        need(new["answer"] == rechecked[special]["answer"])
        rechecked[special] = new
    for k, z in isolated.items():
        rows[k]["isolated"] = clean(z)
        rows[k]["initial_isolated"] = clean(previous[k])
    check = load(work / "recheck-22005.json")["results"]
    need(len(check) == 1 and check[0]["task_id"] == "case_22005")
    rows["silicon/case_22005"]["oracle_repeat"] = {
        "receipt": seal(check[0]),
        "passed": check[0]["verdict"] == "PASS",
        "stage": check[0].get("stage"),
    }
    negative = load(work / "recheck-25004.json")["results"]
    need(len(negative) == 1 and negative[0]["task_id"] == "case_25004")
    rows["silicon/case_25004"]["starter_repeat"] = {
        "receipt": seal(negative[0]),
        "passed": negative[0]["verdict"] == "PASS",
        "stage": negative[0].get("stage"),
        "seed_reports": len(negative[0].get("seed_results", [])),
    }
    models = []
    for group in (
        "pilot",
        "rtllm",
        "chipbench",
        "bleu",
        "qa-other",
        "memory",
        "small-silicon",
    ):
        for r in load(work / (group + "-checked.json")):
            if group == "chipbench" and r["id"] in panel.protocol()["pilot"]:
                continue
            need(
                set(r)
                <= set(
                    permitted
                    + [
                        "answer",
                        "response",
                        "receipt",
                        "model",
                        "input",
                        "prompt",
                        "protocol",
                        "seconds",
                        "tokens",
                        "submitted",
                        "stage",
                        "independent_smoke",
                    ]
                )
            )
            if group == "small-silicon":
                key = r["id"]
                new = rechecked[key].copy()
                need(
                    all(
                        new.get(name) == r.get(name)
                        for name in (
                            "model",
                            "receipt",
                            "response",
                            "answer",
                            "prompt",
                            "input",
                            "tokens",
                            "seconds",
                            "protocol",
                        )
                    ),
                    "changed answer on sandbox replay",
                )
                need(
                    set(new) <= set(r) | {"log_hash", "passed", "stage"}
                    and "detail" not in new
                )
                if "log_hash" in r:
                    new["initial_log_hash"] = r["log_hash"]
                if not isolated[key].get("passed") or rows[key]["status"] != "paired":
                    new.update(status="unvalidated_environment", passed=None)
                r = new
            models.append(r)
    model_summary(models, idx)
    control_summary(rows.values(), idx)
    folder.mkdir(exist_ok=True, parents=True)
    for name, data in [("models", models), ("controls", rows.values())]:
        with (folder / (name + ".jsonl")).open("w") as out:
            for r in sorted(data, key=lambda t: t["id"]):
                print(json.dumps(r, sort_keys=True, allow_nan=False), file=out)
    for name in ("cross", "native-dram", "timing", "first"):
        save(
            folder / (name.removeprefix("native-") + ".json"),
            load(work / (name + ".json")),
            True,
        )
    save(
        folder / "timeout-probes.json", load(work / "timeout-probes-checked.json"), True
    )
    repeated = [
        {
            key: r[key]
            for key in ("id", "answer", "status", "passed", "stage", "log_hash")
            if key in r
        }
        for r in lines(work / "si-seeds.jsonl")
    ]
    silicon_replay(repeated, models)
    save(folder / "si-repeat.json", repeated, True)
    payload = (work / "twins.jsonl").read_text()
    (folder / "twins.jsonl").write_text(payload)
    save(folder / "summary.json", summarize(folder), True)
    save(folder / "manifest.json", manifest(folder), True)
    return verify(folder)

"""Deterministic replay. Model identities, suite types and deadlines are kept separate."""

import hashlib, json, shutil, math, re
from pathlib import Path
import box
from v3 import repos, dram, silicon, eda, sim, swe, fab, timing, native
from assets import sha

ART = Path("results/v3")
INPUT = Path("data/v3")


def _strict_object(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate JSON member")
    return row


def _finite(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number")
    return value


def read(p):
    return json.loads(
        Path(p).read_text(),
        object_pairs_hook=_strict_object,
        parse_float=_finite,
        parse_constant=_finite,
    )


def save(p, obj):
    p = Path(p)
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


def digest(obj):
    return hashlib.sha256(
        json.dumps(
            obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()


def prompts():
    return {
        "repo": read(INPUT / "repo.json"),
        "dram": dram.public(),
        "rtl": sim.prompt("rtl"),
        "dv": sim.prompt("dv"),
        "timing": timing.prompt(),
        "eda": eda.public(),
        "fabA": fab.public("A"),
        "fabB": fab.public("B"),
    }


def deliver(task, dest):
    p = Path(dest)
    if p.exists():
        raise ValueError("use a new empty destination")
    p.mkdir(parents=True)
    if task == "silicon":
        silicon.prepare(p)
    elif task.startswith("swe-"):
        case = next(c for c in swe.cases() if c["id"] == task[4:])
        swe.prepare(case, p)
    elif task in ("repo", "dram", "rtl", "dv", "timing", "eda", "fabA", "fabB"):
        shutil.copy(INPUT / (task + ".json"), p / "prompt.json")
    else:
        raise ValueError("unknown task")


def feedback(task, file):
    p = Path(file)
    if task in ("rtl-probe", "dv-probe"):
        return sim.probe(task[:-6], read(p))
    if task in ("rtl", "dv"):
        return sim.grade(task, p.read_text() if task == "rtl" else read(p))
    if task == "timing":
        return timing.grade(read(p))
    raise ValueError(task)


def manifest(root):
    return {
        str(f.relative_to(root)): sha(f)
        for f in sorted(root.rglob("*"))
        if f.is_file() and "__pycache__" not in f.parts
    }


def build(answers, model, effort):
    box.preflight()
    for name, prompt in prompts().items():
        if read(INPUT / (name + ".json")) != json.loads(json.dumps(prompt)):
            raise ValueError(name)
    if read(INPUT / "repo.json")["tasks"] != repos.public():
        raise ValueError("repo prompt")
    lock = json.loads(Path("data/extensions.json").read_text())[0]
    if sha(dram.SOURCE) != lock["sha256"]:
        raise ValueError("DRAMBench lock")
    q = Path(answers)
    rows = []

    def add(suite, case, cluster, first, last=None, **detail):
        rows.append(
            dict(
                suite=suite,
                id=case,
                cluster=cluster,
                first=bool(first),
                passed=bool(first if last is None else last),
                detail=detail,
            )
        )

    for c in swe.cases():
        k = c["id"]
        baseline = swe.grade(c, "base")
        positive = swe.grade(c, "reference")
        if not baseline["negative_detected"] or positive["state"] != "pass":
            raise RuntimeError("SWE controls " + k)
        answer = read(q / "swe" / (k + ".json"))
        test = swe.grade(c, "candidate", answer)
        if test["state"] == "harness_error":
            raise RuntimeError(k)
        add(
            "swe",
            k,
            c["repo"],
            test["state"] == "pass",
            files=sorted(answer) if type(answer) == dict else [],
            test=test,
            baseline=baseline,
            reference=positive,
        )
    repo = read(q / "repo/response.json")
    for key in repos.BASE:
        t = repos.judge(key, repo.get(key))
        add("repo", key, key, t["passed"], test=t)
    for kind in ("rtl", "dv", "timing"):
        stage = q / kind
        extra = {}
        if kind != "timing":
            extra["probe"] = feedback(kind + "-probe", stage / "probe.json")
        rounds = []
        files = sorted(stage.glob("r*." + ("v" if kind == "rtl" else "json")))
        cap = 4 if kind == "timing" else 2
        if not 1 <= len(files) <= cap:
            raise ValueError("round count " + kind)
        for i, p in enumerate(files, 1):
            if p.stem != "r" + str(i) or (rounds and rounds[-1]["passed"]):
                raise ValueError("illegal continuation")
            rounds.append(feedback(kind, p))
        add(
            "debug",
            kind,
            "queue" if kind != "timing" else "nangate45",
            rounds[0]["passed"],
            rounds[-1]["passed"],
            rounds=rounds,
            **extra,
        )
    for key in eda.TASKS:
        test = eda.grade(key, (q / "eda" / (key + ".py")).read_text())
        add("eco", key, "gds_sqlite", test["passed"], test=test)
    snapshots = {s: fab.grade(s, read(q / "fab" / (s + ".json"))) for s in "AB"}
    for ep in snapshots["A"]:
        a, b = (snapshots[s][ep] for s in "AB")
        add("fab", ep, ep, a["passed"] and b["passed"], A=a, B=b)
    fab_stats = _fab_stats(snapshots)
    expected = dram.ground()
    response = read(q / "dram/response.json")
    for k, answer in expected.items():
        a = response.get(k)
        add(
            "petri",
            k,
            "ddr3_1600",
            type(a) == list and all(type(v) == int for v in a) and a == answer,
            expected=answer,
            answer=a,
        )
    result = silicon.grade(q / "silicon/response.v")
    add(
        "silicon",
        "case_0013",
        "analogdevicesinc/hdl",
        result["submission"]["reward"] == 1,
        native=result,
    )
    report = dict(
        protocol="dram-engineering-0.3",
        model=model,
        effort=effort,
        source="offline-response-replay",
        dataset=digest(manifest(INPUT)),
        answers=manifest(q),
        suites=_summaries(rows),
        manufacturing=fab_stats,
        items=rows,
    )
    validate_report(report)
    return report


def _summaries(rows):
    summaries = []
    for name in dict.fromkeys(x["suite"] for x in rows):
        z = [x for x in rows if x["suite"] == name]
        summaries.append(
            dict(
                suite=name,
                total=len(z),
                first=sum(x["first"] for x in z),
                passed=sum(x["passed"] for x in z),
                clusters=len({x["cluster"] for x in z}),
            )
        )
    return summaries


def _fab_stats(snapshots):
    fab_stats = {}
    for s in "AB":
        lots = [t for e in snapshots[s].values() for t in e["lots"]]
        fab_stats[s] = {
            "lots": len(lots),
            **{
                k: sum(t[k] for t in lots)
                for k in ["passed", "critical", "escape", "unsafe", "unnecessary_hold"]
            },
        }
    fab_stats["changed"] = sum(
        x["expected"] != y["expected"]
        for ep in snapshots["A"]
        for x, y in zip(snapshots["A"][ep]["lots"], snapshots["B"][ep]["lots"])
    )
    return fab_stats


def published():
    ans = ART / "answers"
    report = build(ans, "gpt-6.3-astra", "max")
    report.update(
        date="2026-12-17",
        sessions=12,
        api_calls=0,
        source="independent chat respondents, model selection only; no provider attestation",
    )
    return report


def save_official():
    f = ART / "max.json"
    if f.exists():
        raise FileExistsError(f)
    save(f, published())


def _debug(k, d, required):
    """Require a real probe and a legal first-to-last trajectory."""
    if k in ("rtl", "dv"):
        probe = d["probe"]
        if not 1 <= len(probe.get("reference", [])) <= 32 or probe.get("invalid_probe"):
            raise ValueError("missing or invalid probe")
        required.add(k + "/probe.json")
    rounds = d["rounds"]
    if not 1 <= len(rounds) <= (4 if k == "timing" else 2):
        raise ValueError("invalid round count")
    for i, result in enumerate(rounds, 1):
        ext = "v" if k == "rtl" else "json"
        required.add(f"{k}/r{i}.{ext}")
        if type(result["passed"]) != bool or (i < len(rounds) and result["passed"]):
            raise ValueError("bad debug continuation")
        if k == "timing" and result.get("stage") != "format":
            arrivals = result["arrivals"]
            if len(arrivals) != 3 or any(
                len(row) != 2 or any(type(v) != int for v in row) for row in arrivals
            ):
                raise ValueError("invalid arrivals")
            slacks = [
                [lo - a, b - hi] for (lo, hi), (a, b) in zip(arrivals, timing.TARGETS)
            ]
            budget = result["budget_left"]
            if (
                type(budget) != int
                or not -44 <= budget <= 19
                or digest(slacks) != digest(result["slacks"])
                or (min(sum(slacks, []) + [budget]) >= 0) != result["passed"]
            ):
                raise ValueError("timing evidence mismatch")
        if not result["passed"]:
            continue
        if result.get("stage") or (
            k == "rtl" and result["cycles"] != len(sim.regression(1027))
        ):
            raise ValueError("failed stage or missing cycles")
        if k == "dv":
            mutants = result["mutants"]
            n = len(result["reference"])
            if (
                not 1 <= n <= 14
                or set(mutants) != {f"M{x}" for x in range(len(sim.MUT))}
                or any(
                    not m
                    or type(m["cycle"]) != int
                    or not 0 <= m["cycle"] < n
                    or m["observed"] == result["reference"][m["cycle"]]
                    for m in mutants.values()
                )
            ):
                raise ValueError("missing mutation evidence")
    return rounds[0]["passed"], rounds[-1]["passed"]


def _case_result(suite, k, d, cases, snapshots):
    """Cross-check submitted pass labels against the evidence, without executing code."""
    if suite == "swe":
        c = cases[k]
        f, p = len(c["fail_to_pass"]), len(c["pass_to_pass"])
        if (
            d["baseline"]["negative_detected"] is not True
            or d["reference"]["state"] != "pass"
        ):
            raise ValueError("bad SWE controls")
        t = d["test"]
        if t["state"] not in {
            "pass",
            "regression",
            "tests_failed",
            "format",
            "timeout",
        }:
            raise ValueError("SWE verifier error")
        if t["state"] == "pass" and (
            [t["f2p"], t["p2p"], t["expected_f2p"], t["expected_p2p"]] != [f, p, f, p]
            or t["passed"] < f + p
            or t["failed"] != 0
        ):
            raise ValueError("missing target or regression tests")
        return t["state"] == "pass"
    if suite == "repo":
        t = d["test"]
        if t["passed"] and (
            t["total"] != len(list(repos.vectors(k)))
            or t["matched"] != t["total"]
            or t["exit"] != 0
            or len(set(t["files"])) < 2
        ):
            raise ValueError("missing repository checks")
        return t["passed"]
    if suite == "eco":
        t = d["test"]
        if t["passed"]:
            checks = t["checks"]
            statuses = [("stale", "conflict"), ("wrong_owner", "conflict")]
            if k == "eco":
                statuses.append(("bad_target", "error:ValueError"))
            statuses += [
                ("failure", "error:IntegrityError"),
                ("retry", "ok"),
                ("replay", "already"),
                ("repeat", "already"),
            ]
            expected = [dict(step=s, status=v, unexpected=[]) for s, v in statuses]
            if len(checks) != 2 or any(
                c["passed"] is not True or c["steps"] != expected for c in checks
            ):
                raise ValueError("unverified ECO steps")
        return t["passed"]
    if suite == "fab":
        for s in "AB":
            phase = d[s]
            # The original report omits submitted recalibration IDs. A pass
            # requires complete correct actions; incorrect IDs can still fail it.
            expected = fab.label(fab.make()[s][k])
            actions = [lot["action"] for lot in phase["lots"]]
            judged = fab.grade(s, {k: dict(expected, actions=actions)})[k]
            if (
                type(phase["passed"]) != bool
                or phase["expected"] != expected
                or digest(phase["lots"]) != digest(judged["lots"])
                or (phase["passed"] and not judged["passed"])
            ):
                raise ValueError("fabrication action evidence mismatch")
            snapshots[s][k] = phase
        return d["A"]["passed"] and d["B"]["passed"]
    if suite == "petri":
        answer = d["answer"]
        return (
            type(answer) == list
            and all(type(x) == int for x in answer)
            and len(answer) == len(dram.TASKS[k][1])
            and answer == d["expected"]
        )
    if suite == "silicon":
        values = {}
        for name in ("starter", "positive", "submission"):
            raw = dict(mode="candidate", results=[d["native"][name]], total_tasks=1)
            value = native.si_results(raw)["rewards"][k]
            if value is None:
                raise ValueError("incomplete native evidence")
            values[name] = value
        if values["starter"] != 0 or values["positive"] != 1:
            raise ValueError("bad silicon controls")
        return values["submission"] == 1
    raise ValueError("unknown suite")


def _check_report(report):
    if report["protocol"] != "dram-engineering-0.3" or report["dataset"] != digest(
        manifest(INPUT)
    ):
        raise ValueError("engineering protocol or task digest mismatch")
    if any(
        type(report[f]) != str or not report[f].strip()
        for f in ("model", "effort", "source")
    ):
        raise ValueError("missing model metadata")
    cases = native.unique(swe.cases(), "id")
    groups = {
        "swe": {k: row["repo"] for k, row in cases.items()},
        "repo": {k: k for k in repos.BASE},
        "debug": {"rtl": "queue", "dv": "queue", "timing": "nangate45"},
        "eco": dict.fromkeys(eda.TASKS, "gds_sqlite"),
        "fab": {k: k for k in fab.make()["A"]},
        "petri": dict.fromkeys(dram.TASKS, "ddr3_1600"),
        "silicon": {"case_0013": "analogdevicesinc/hdl"},
    }
    expected = {(s, k): c for s, ids in groups.items() for k, c in ids.items()}
    rows = report["items"]
    if (
        len(rows) != len(expected)
        or {(x["suite"], x["id"]) for x in rows} != expected.keys()
    ):
        raise ValueError("different task set")
    required = {
        "dram/response.json",
        "repo/response.json",
        "fab/A.json",
        "fab/B.json",
        "silicon/response.v",
    }
    required.update(f"swe/{k}.json" for k in cases)
    required.update(f"eda/{k}.py" for k in eda.TASKS)
    snapshots = {"A": {}, "B": {}}
    for row in rows:
        s, k, d = row["suite"], row["id"], row["detail"]
        if s == "debug":
            first, last = _debug(k, d, required)
        else:
            first = last = _case_result(s, k, d, cases, snapshots)
        if (
            row["cluster"] != expected[s, k]
            or type(first) != bool
            or type(last) != bool
            or row["first"] is not first
            or row["passed"] is not last
        ):
            raise ValueError("cluster or verdict mismatch " + k)
    answers = report["answers"]
    if (
        not required <= answers.keys()
        or any(not re.fullmatch("[a-f0-9]{64}", h) for h in answers.values())
        or any(
            re.fullmatch(r"(rtl|dv|timing)/r\d+\.(json|v)", path)
            for path in answers.keys() - required
        )
    ):
        raise ValueError("incomplete or inconsistent answer manifest")
    summaries = native.unique(report["suites"], "suite")
    if digest(summaries) != digest(native.unique(_summaries(rows), "suite")):
        raise ValueError("inconsistent suite summaries")
    if digest(report["manufacturing"]) != digest(_fab_stats(snapshots)):
        raise ValueError("inconsistent manufacturing risk counts")


def validate_report(report):
    """Check internal consistency. Only replay can establish actual test behavior."""
    try:
        _check_report(report)
    except (KeyError, IndexError, TypeError, AttributeError) as err:
        raise ValueError("malformed engineering evidence") from err


def validate():
    fixed = read(ART / "max.json")
    if fixed["answers"] != manifest(ART / "answers"):
        raise ValueError("artifact hash mismatch")
    validate_report(fixed)
    return fixed

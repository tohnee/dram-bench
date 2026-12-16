"""Deterministic replay. Model identities, suite types and deadlines are kept separate."""

import hashlib, json, shutil
from pathlib import Path
import box
from v3 import repos, dram, silicon, eda, sim, swe, fab, timing
from assets import sha

ART = Path("results/v3")
INPUT = Path("data/v3")


def read(p):
    return json.loads(Path(p).read_text())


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
    return dict(
        protocol="dram-engineering-0.3",
        model=model,
        effort=effort,
        source="offline-response-replay",
        dataset=digest(manifest(INPUT)),
        answers=manifest(q),
        suites=summaries,
        manufacturing=fab_stats,
        items=rows,
    )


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


def validate():
    fixed = read(ART / "max.json")
    if fixed["dataset"] != digest(manifest(INPUT)) or fixed["answers"] != manifest(
        ART / "answers"
    ):
        raise ValueError("artifact hash mismatch")
    keys = [(x["suite"], x["id"]) for x in fixed["items"]]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicates")
    if {s["suite"] for s in fixed["suites"]} != {s for s, _ in keys}:
        raise ValueError("suite mismatch")
    for s in fixed["suites"]:
        z = [x for x in fixed["items"] if x["suite"] == s["suite"]]
        if s["total"] != len(z) or any(
            sum(x[k] for x in z) != s[k] for k in ("first", "passed")
        ):
            raise ValueError(s["suite"])
    return fixed

"""DRAM Bench public calibration, grading and prospective comparison CLI."""

import argparse
import json
import sys
from pathlib import Path

from v6 import rd
from v6.seal import digest, read, require, unique
from v7 import engineering as eng
from v7 import external as x
from v7 import panel, priority
from v7.external import R

SUITES = (
    "cvdp",
    "drampy",
    "circuits",
    "micius",
    "ddr",
    "power",
    "etch",
    "semi",
    "dream",
    "latency",
    "pilot",
    "timing-certificate",
    "eco",
)


def parse(s):
    return json.loads(
        s, object_pairs_hook=unique, parse_constant=lambda v: require(False)
    )


def latency():
    prompts = {}
    answers = {}
    for k, r in read(R / "sim.json").items():
        cfg, s = k.split("/")
        prompts[k] = {
            "simulator": "DRAMsim3",
            "config": cfg,
            "reads": 2048,
            "stride_bytes": int(s),
            "schedule": "address = i * stride at cycle i from i=0",
            "unit": "cycles",
        }
        answers[k] = r["mean_cycles"]
    for k, r in read(R / "dramsys.json").items():
        prompts[k] = {
            "simulator": "DRAMSys",
            "config": k + "-example.json",
            "definition": "BEGIN_REQ through END_RESP",
            "unit": "ps",
        }
        answers[k] = r["mean_ps"]
    return prompts, answers


def export(s):
    if s == "cvdp":
        return {
            "prompt": priority.cvdps()["verified"]["input"]["prompt"],
            "format": "JSON string containing synthesizable RTL. No system calls, directives, hierarchical probes or DPI.",
        }
    if s == "circuits":
        return priority.memory_questions(read(R / "circuits.json"))[0]
    if s == "micius":
        return {
            "rows": read(R / "micius.json")["runs"],
            "task": "Fixed in-plane vectors and fractional coordinates, c-axis only. Identify adjacent structure ids bracketing zero zz traction. Linearly interpolate c in angstrom within 0.0001. Existing tolerance 0.1 GPa. Return bracket, c, computed, free_axis, full_relaxation, existing_acceptable.",
        }
    if s == "drampy":
        return {
            "parameters": ["tRCD", "tRAS", "tRFC"],
            "relations": list(priority.model()),
            "format": "One parameter plus integer cycle offset -8..8 per relation, as [symbol, offset]. DDR3/4. Activation gates column access and minimum active time. Refresh recovery gates activation.",
        }

    if s == "ddr":
        return x.command_cases()[0]
    if s == "dream":
        data = read(R / "dream.json")
        return {
            "rows": data["rows"],
            "questions": data["questions"],
            "goal": "Meet all inclusive limits. Maximize bw_gbytes then minimize worst_power_w. Submit one tied ID or infeasible.",
        }
    if s == "semi":
        return x.shuffle_semi(x.semi())[0]
    if s == "power":
        return x.hbm_cases()[0]
    if s == "etch":
        return x.etch_cases()[0]
    if s == "latency":
        return latency()[0]
    if s == "pilot":
        return {r["id"]: r["prompt"] for r in read(panel.P / "prompts.json")}
    if s == "timing-certificate":
        return {
            "drives": [1, 2, 4, 8],
            "areas": "sum of drives, three paths with three buffers each",
            "budget": 28,
            "windows": eng.sta.TARGETS,
            "trace": [
                {k: t[k] for k in ("path", "cells", "arrival")}
                for t in read(R / "sweep.json")["trace"]
            ],
            "goal": "Compute minimum sum satisfying all delay windows and feasibility under budget.",
        }
    if s == "eco":
        return {
            "drives": [1, 2, 4, 8],
            "budget": 32,
            "loads": eng.sta.PATHS,
            "windows": eng.sta.TARGETS,
            "units": "0.01 ps",
            "format": "1-4 attempts, each with cells (three paths of three drive strengths) and offsets (three via left edges in nm, 200..9000 grid 100, pitch >=400).",
        }
    raise ValueError("unknown suite")


def grade(s, p):
    if s == "cvdp":
        return priority.controller_grade(p)
    if s == "circuits":
        return priority.memory_grade(
            priority.memory_questions(read(R / "circuits.json"))[1], p
        )
    if s == "drampy":
        return priority.device_grade(p, read(R / "drampy.json")["rows"])
    if s == "micius":
        return priority.ge_grade(read(R / "micius.json")["runs"], p)

    if s == "ddr":
        return x.command_grade(x.command_cases()[1], p)
    if s == "semi":
        return x.semi_grade(x.shuffle_semi(x.semi())[1], p)
    if s == "power":
        return x.hbm_score(x.hbm_cases()[1], p)
    if s == "etch":
        return x.etch_grade(x.etch_cases()[1], p)
    if s == "dream":
        return x.design_grade(read(R / "dream.json"), p)
    if s == "pilot":
        return panel.analyze(read(panel.P / "answers.json"), p)
    if s == "latency":
        pub, gold = latency()
        require(p.keys() == gold.keys() and all(x.number(a) > 0 for a in p.values()))
        return {
            k: {
                "unit": pub[k]["unit"],
                "absolute_error": abs(p[k] - y),
                "ape_pct": abs(p[k] - y) * 100 / y,
            }
            for k, y in gold.items()
        }
    if s == "timing-certificate":
        cert = eng.certificate(read(R / "sweep.json")["trace"], 28)
        expected = {"minimum": cert["minimum"], "feasible": cert["feasible"]}
        return {"passed": digest(p) == digest(expected)}
    if s == "eco":
        return eng.attempts(p)
    raise ValueError("unknown suite")


def controls():
    out = {}
    dd = export("ddr")
    from v7.protocol import violations

    preds = {
        k: [
            not violations(r["speed"], r["width"], r["prefix"], [t, *r["query"]])
            for t in r["ticks"]
        ]
        for k, r in dd.items()
    }
    out["ddr"] = {
        "replay": grade("ddr", preds),
        "allow": grade("ddr", {k: [True] * 3 for k in dd}),
        "deny": grade("ddr", {k: [False] * 3 for k in dd}),
    }
    _semi, g = x.shuffle_semi(x.semi())
    out["semi"] = {
        "relabel": grade("semi", {k: v[2] for k, v in g.items()}),
        "always_A": grade("semi", {k: "A" for k in g}),
    }
    d = export("dream")
    exact = {
        i: (x.choose(d["rows"], q) or ["infeasible"])[0]
        for i, q in d["questions"].items()
    }
    fastest = max(d["rows"], key=lambda k: d["rows"][k]["bw_gbytes"])
    out["dream"] = {
        "oracle": grade("dream", exact),
        "fastest": grade("dream", dict.fromkeys(exact, fastest)),
        "always_reject": grade("dream", dict.fromkeys(exact, "infeasible")),
    }
    out["latency"] = grade("latency", latency()[1])
    out["wires"] = panel.wire_checks()
    return out


def native(s):
    runners = {
        "cvdp": priority.host_controls,
        "drampy": priority.dram_run,
        "circuits": priority.circuits,
        "micius": priority.ge_run,
        "power": x.power_run,
        "etch": x.etch_run,
        "sim": x.sim_run,
        "dramsys": x.sys_run,
        "dream": x.dream_run,
        "sweep": eng.explore,
        "eda": eng.eda_controls,
        "litedram": eng.lite_controls,
        "controls": controls,
    }
    if s == "hwe":
        return {str(n): eng.hardware(n) for n in eng.MARK}
    if s == "semi":
        return x.regrade_semi(read(R / "semi.json")["answers"])
    return runners[s]()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("export", "grade"):
        a = sub.add_parser(name)
        a.add_argument("suite", choices=SUITES)
        if name == "grade":
            a.add_argument("path", type=Path)
    sub.add_parser("eco-session")
    a = sub.add_parser("lite")
    a.add_argument("action", choices=("export", "grade", "extension"))
    a.add_argument("path", type=Path)
    sub.add_parser("install")
    sub.add_parser("verify")
    a = sub.add_parser("check-replay")
    a.add_argument("path", type=Path)
    sub.add_parser("wires")
    a = sub.add_parser("native")
    a.add_argument(
        "suite",
        choices=(
            "cvdp",
            "drampy",
            "circuits",
            "micius",
            "hwe",
            "power",
            "dream",
            "sim",
            "dramsys",
            "etch",
            "litedram",
            "sweep",
            "eda",
            "semi",
            "controls",
        ),
    )
    a = sub.add_parser("archive")
    a.add_argument("path")
    a = sub.add_parser("hwe")
    a.add_argument("item", type=int, choices=list(eng.MARK))
    a.add_argument("action", choices=("export", "grade"))
    a.add_argument("path", type=Path)
    for name in ("freeze", "infer", "compare", "plan", "shadow"):
        a = sub.add_parser(name)
        a.add_argument("path", type=Path)
    a = sub.add_parser("score")
    a.add_argument("plan")
    a.add_argument("digest")
    a.add_argument("responses")
    a.add_argument("--receipts", type=Path)
    a = sub.add_parser("forecast")
    a.add_argument("plan")
    a.add_argument("digest")
    a.add_argument("responses")
    a.add_argument("cutoff", type=int)
    a.add_argument("--receipts", type=Path)
    a = sub.add_parser("forward")
    a.add_argument("spec")
    a.add_argument("digest")
    a.add_argument("rows")
    a = p.parse_args()
    op = a.cmd
    if op == "export":
        return export(a.suite)
    if op == "grade":
        return grade(a.suite, parse(a.path.read_text()))
    if op == "native":
        return native(a.suite)
    if op == "eco-session":
        for report in eng.session(iter(sys.stdin)):
            print(json.dumps(report), flush=True)
        return None
    if op == "lite":
        if a.action == "export":
            rd.export(481, a.path)
            return {"ready": True}
        if a.action == "extension":
            return {"next_requirement": rd.NEXT}
        return eng.lite_candidate(read(a.path))
    if op == "install":
        x.install()
        priority.fetch()
        rd.fetch()
        return {"assets": len(x.S)}
    if op == "archive":
        return x.archive(a.path)
    if op == "hwe":
        if a.action == "export":
            a.path.mkdir()
            eng.hwe_source(a.item, a.path)
            return {"ready": True}
        return eng.hardware(a.item, read(a.path))
    if op == "check-replay":
        from v7.verify import check_replay

        return check_replay(a.path)
    if op == "verify":
        from v7.verify import verify

        return verify()
    if op == "freeze":
        panel.freeze(a.path)
        return read(a.path / "lock.json")
    if op == "infer":
        panel.infer(a.path)
        return panel.compare(a.path)
    if op == "compare":
        return panel.compare(a.path)
    if op == "wires":
        return panel.wire_checks()
    if op == "plan":
        return panel.register(read(a.path))
    if op in ("score", "forecast"):
        from v6.seal import private

        plan = read(a.plan)["plan"]
        if plan["scope"] == "held-out":
            private(a.plan)
            private(a.responses)
        folder = private(a.receipts) if a.receipts else None
        score = panel.scoreboard(plan, a.digest, read(a.responses), folder)
        if op == "forecast":
            spec = panel.forecast(plan, score, a.cutoff)
            return {"forecast": spec, "sha256": digest(spec)}
        return score
    if op == "forward":
        from v6.seal import private

        return panel.validate_forward(
            read(private(a.spec))["forecast"], a.digest, read(private(a.rows))
        )
    if op == "shadow":
        from v6.seal import private

        return panel.shadow(**read(private(a.path)))


if __name__ == "__main__":
    result = main()
    if result is not None:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=1))

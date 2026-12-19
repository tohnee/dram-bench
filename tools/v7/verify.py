"""Offline receipt verification and independent recomputation, without model weights or network."""

from itertools import product
from pathlib import Path
from statistics import mean

from v6 import seal

from . import engineering as eng
from . import panel, report
from . import protocol as ddr
from .external import R, choose, design_grade, digest, read, require, sha


def grid(trace):
    need = set(product(range(3), product(eng.sta.DRIVES, repeat=3)))
    best = [None] * 3
    for t in trace:
        i = t["path"]
        c = tuple(t["cells"])
        require((i, c) in need)
        need.remove((i, c))
        low, high = eng.sta.TARGETS[i]
        a, b = t["arrival"]
        require(a <= b and t["hold"] == a - low and t["setup"] == high - b)
        if a >= low and b <= high:
            best[i] = min(best[i] or sum(c), sum(c))
    require(not need and all(best))
    return sum(best)


def index():
    files = [
        Path("tools/v7/dashboard.html"),
        Path("requirements-v7.txt"),
        Path("tools/bench7.py"),
        Path("tools/v3/sources.py"),
        Path("tools/v5/cvdp.py"),
        Path("tools/v5/dram_native.py"),
        Path("data/v5/cvdp-lock.json"),
        Path("data/v5/dram-lock.json"),
        Path("data/v3/lock.json"),
        Path("data/v3/index.json"),
        Path("vendor/DRAMBench.tar.gz"),
        Path("tools/box.py"),
        Path("tools/run.py"),
        Path("tools/v3/timing.py"),
        Path("tools/v5/compliance.py"),
        Path("tools/v4/memory.py"),
        Path("tools/v4/panel.py"),
        Path("tools/weights.py"),
        Path("data/extensions.json"),
        Path("vendor/ramulator2.tar.gz"),
        Path("results/v5/dram-native.json"),
        Path("results/v6/closure.json"),
    ]
    for p in ("tools/v7", "data/v7", "results/v7", "tools/v6", "data/v6"):
        files.extend(
            f
            for f in Path(p).rglob("*")
            if f.is_file()
            and f.suffix in (".json", ".py", ".jsonl", ".csv", ".sh", ".txt")
            and f != R / "checksums.json"
        )
    files.extend(Path("tests").glob("test_*_v7.py"))
    return {str(p): sha(p.read_bytes()) for p in sorted(files)}


def replay(rows):
    out = []
    for r in rows:
        actual = [
            ddr.violations(r["speed"], r["width"], r["prefix"], [t, *r["query"]])
            for t in r["ticks"]
        ]
        require([not v for v in actual] == r["expected"])
        out.append(
            dict(
                **r,
                gates=actual,
                device=r["expected"],
                evidence=digest([r, r["expected"], actual]),
            )
        )
    return out


def verify():
    public_slices()
    require(report.PAGE.read_text() == report.render())
    frozen = read(R / "checksums.json")
    require(index() == frozen)
    trial = read(R / "ddr.json")
    require(trial["source_lock"] == digest(read("data/extensions.json")[1]))
    require(
        trial["rows"] == replay(ddr.probes())
        and trial["mutations"] == ddr.mutations(trial["rows"])
    )
    for seed, check in trial["metamorphic"].items():
        require(digest(replay(ddr.probes(int(seed)))) == check["digest"])
    require(trial["standard_baseline"] is None and trial["closure"] is False)
    require(seal.queue() == read("data/v6/disputes.json") and len(seal.queue()) == 6)
    controls = read(R / "controls.json")
    require(
        controls["ddr"]["allow"]["unsafe"] == 144
        and controls["ddr"]["deny"]["false_reject"] == 240
    )
    for k in ("pilot", "balanced"):
        folder = R / k
        require(panel.compare(folder) == read(folder / "report.json"))
    keys = read(panel.P / "answers.json")
    require(
        all(
            sum(v["yes"] for v in keys.values() if v["track"] == name) == 10
            for name in {v["track"] for v in keys.values()}
        )
    )
    require(controls["wires"] == panel.wire_checks())
    plan = panel.register(read("data/v7/plan.example.json"))
    require(len(plan["plan"]["jobs"]) == 2160)
    require(len(read(R / "semi.json")["answers"]) == 167)
    for model in read(R / "power.json")["results"].values():
        require(len(model["predictions_mw"]) == 28)
        for row in model["score"].values():
            require(
                len(row["mape_pct"]) == 14
                and mean(row["mape_pct"].values()) == row["macro_mape_pct"]
            )
    for row in read(R / "dramsys.json").values():
        require(
            row["bytes"] * 1000 / row["ticks_ps"] == row["computed_GBs"]
            and abs(row["computed_GBs"] - row["reported_GBs"]) < 0.0051
        )
    for row in read(R / "sim.json").values():
        require(row["reads"] == 2048)
    for name in ("median", "inverse_distance_squared"):
        r = read(R / "etch.json")[name]
        require(
            len(r["wafer_mae"]) == 23
            and r["hidden"] == 1840
            and mean(r["wafer_mae"].values()) == r["mae"]
        )
    dream = read(R / "dream.json")
    ans = {
        i: (choose(dream["rows"], q) or ["infeasible"])[0]
        for i, q in dream["questions"].items()
    }
    require(design_grade(dream, ans) == controls["dream"]["oracle"])
    for n in eng.MARK:
        record = read(R / f"hwe-{n}.json")
        require(
            record["delivered"]
            and not record["base"]["passed"]
            and record["repair"]["passed"]
        )
    projects = read(R / "litedram.json")
    require(
        all(
            not v["base"]["passed"] and v["repair"]["passed"] for v in projects.values()
        )
        and projects["481"]["delivered"]
    )
    sweep = read(R / "sweep.json")
    minimum = grid(sweep["trace"])
    eda = read(R / "eda.json")
    require(
        minimum == eda["original"]["minimum"] == eda["development"]["minimum"] == 31
    )
    require(
        not eda["original"]["feasible"]
        and eda["development"]["feasible"]
        and eda["trial"]["delivered"]
    )
    require(
        [x["result"]["stage"] for x in eda["trial"]["history"]]
        == ["timing", "layout", "restarted"]
    )
    return {
        "locked": len(frozen),
        "histories": len(trial["rows"]),
        "calls": 720,
        "planned": len(plan["plan"]["jobs"]),
        "disputes_pending": 6,
        "enterprise_acceptance": "pending",
        "jedec_coverage": None,
        "frontier_runs": 0,
        "production_authority": False,
    }


NATIVE = (
    "circuits",
    "controls",
    "cvdp",
    "drampy",
    "dramsys",
    "dream",
    "eda",
    "etch",
    "hwe",
    "litedram",
    "micius",
    "power",
    "semi",
    "sim",
)


def stable(obj):
    if type(obj) == dict:
        return {k: stable(v) for k, v in obj.items() if k != "log_sha256"}
    if type(obj) == list:
        return [stable(v) for v in obj]
    return obj


def check_replay(path):
    checks = {}
    for name in NATIVE:
        p = path / ("replay-" + name + ".json")
        actual = read(p)
        if name == "hwe":
            expected = stable({str(n): read(R / f"hwe-{n}.json") for n in eng.MARK})
            actual = stable(actual)
        elif name == "semi":
            expected = read(R / "semi.json")["summary"]
        else:
            expected = read(R / (name + ".json"))
        if digest(actual) != digest(expected):
            raise ValueError("replay disagreement: " + name)
        checks[name] = digest(actual)
    return checks


def public_slices():
    from . import priority

    h = read(R / "cvdp.json")
    require(
        h["bypass"]["verified"]["status"] == h["bypass"]["nvidia"]["status"] == "passed"
    )
    require(
        h["renamed"]["nvidia"]["status"] == "error"
        and h["renamed"]["verified"]["status"] == "passed"
    )
    require(
        all(
            r["local"]["passed"] == (n in ("timed", "renamed"))
            and r["local"]["ticks"] == len(priority.pattern())
            for n, r in h.items()
        )
    )
    require(len(h) == 9)
    nets = read(R / "drampy.json")
    require(
        nets["control"]
        == priority.device_grade(priority.model(), priority.expected_windows())
    )
    require(
        len(nets["mutants"]) == 8 and all(m["mistakes"] == 6 for m in nets["mutants"])
    )
    for row in nets["rows"]:
        require(all(t == [False, True, True] for t in row["native"].values()))
    m = read(R / "micius.json")
    require(
        priority.ge_answer(m["runs"]) == m["local_linear_interpolation"]
        and len(m["runs"]) == 9
        and m["inputs"] == 1
    )
    circuits = read(R / "circuits.json")
    require(len(circuits) == 12)
    for k, v in circuits.items():
        require(
            priority.memory_pass(k.split("/")[0], v["meas"])
            == v["passed"]
            == k.endswith("/nominal")
        )
    receipt = read(R / "repeat.json")
    require(set(receipt["matched"]) == set(NATIVE) and receipt["recovery_rounds"] == 20)

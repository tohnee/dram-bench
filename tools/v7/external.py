"""Score public calibration tasks. Keep per-source units and denominators separate."""

import csv
import importlib.util
import json
import math
import random
import subprocess
import tarfile
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from v6.seal import digest, read, require, sha

V = Path("vault/v7")
R = Path("results/v7")
S = read("data/v7/sources.json")
ETCH = "Si_Oxide_etch_89_points.csv"


def save(p, x):
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1) + "\n")


def asset(k, fetch=False):
    f = V / k
    if not f.exists() and fetch:
        f.parent.mkdir(exist_ok=True, parents=True)
        tmp = f.with_suffix(".partial")
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "--retry",
                "3",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                *(
                    ["-r", f"0-{S[k]['end']}", "--max-filesize", str(S[k]["end"] + 1)]
                    if "end" in S[k]
                    else []
                ),
                S[k]["url"],
                "-o",
                tmp,
            ],
            check=True,
        )
        require(sha(tmp.read_bytes()) == S[k]["sha256"])
        tmp.replace(f)
    require(sha(f.read_bytes()) == S[k]["sha256"])
    return f


def install():
    for k in S:
        f = asset(k, True)
        if f.suffix != ".tgz":
            continue
        dest = f.with_suffix("")
        if not dest.exists():
            with tarfile.open(f) as tf, tempfile.TemporaryDirectory(dir=V) as d:
                tf.extractall(d, filter="data")
                [top] = Path(d).iterdir()
                top.rename(dest)
        if f.stem == "DreamRAM":
            continue
        if f.stem == "DRAMsim3":
            compat(
                dest / "src/cpu.h",
                "    virtual void ClockTick() = 0;",
                "    virtual ~CPU() = default;\n    virtual void ClockTick() = 0;",
            )
        cmds = (
            [
                ["cmake", "--preset", "release"],
                ["cmake", "--build", "--preset", "release", "-j4"],
            ]
            if f.stem == "HBM-Power"
            else [
                [
                    "cmake",
                    "-S",
                    ".",
                    "-B",
                    "build",
                    "-DCMAKE_BUILD_TYPE=Release",
                    (
                        "-DCMAKE_CXX_FLAGS_RELEASE=-O1 -DNDEBUG"
                        if f.stem == "DRAMSys"
                        else "-DCMAKE_CXX_FLAGS_RELEASE=-O3 -DNDEBUG"
                    ),
                ],
                ["cmake", "--build", "build", "-j4"],
            ]
        )
        subprocess.run(cmds[0], cwd=dest, check=True)
        if f.stem == "DRAMSys":
            hdr = dest / "build/_deps/drampower-src/src/DRAMPower/DRAMPower/util/dbi.h"
            for vec in ("m_inversions", "m_lastbeat"):
                compat(
                    hdr,
                    "for (const auto& entry : " + vec + ")",
                    "for (const bool entry : " + vec + ")",
                )
        subprocess.run(cmds[1], cwd=dest, check=True)


def compat(f, old, new):
    src = f.read_text()
    if new in src:
        return
    require(src.count(old) == 1)
    f.write_text(src.replace(old, new))


def number(x):
    require(type(x) in (int, float) and math.isfinite(x))
    return x


def power_grade(g, p):
    require(g and g.keys() == p.keys())
    errors = {}
    for k, actual in g.items():
        require(actual and number(p[k]) > 0 and all(number(x) > 0 for x in actual))
        errors[k] = 100 * mean(abs(p[k] - x) / x for x in actual)
    return {
        "workloads": len(g),
        "measurements": sum(map(len, g.values())),
        "macro_mape_pct": mean(errors.values()),
        "mape_pct": errors,
    }


def hbm_cases():
    tar = asset("HBM-Power.tgz")
    d = tar.with_suffix("") / "case_studies/hbm2_model_comparison"
    # Check extracted executable inputs against the locked archive.
    with tarfile.open(tar) as tf:
        for m in tf:
            f = Path(*Path(m.name).parts[1:])
            if (
                m.isfile()
                and str(f).startswith("case_studies/hbm2_model_comparison/")
                and f.suffix in (".csv", ".json", ".py")
            ):
                require(
                    (tar.with_suffix("") / f).read_bytes() == tf.extractfile(m).read()
                )
    spec = importlib.util.spec_from_file_location("hbm", d / "mape_summary.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    pub = {}
    gold = {}
    for i, pattern in enumerate(["allzeros", "random"], 1):
        gt = m.load_gt(d / "data" / ("ground_truth_" + pattern + ".csv"))
        for stem, *tests in m.WORKLOADS:
            chips = gt[tests[i - 1]]
            require(len(chips) == (17 if stem.startswith("bs") else [35, 18][i - 1]))
            trace = d / "traces" / (stem + ".csv")
            with trace.open() as f:
                counts = Counter()
                for row in csv.DictReader(f):
                    counts[row["command"]] += 1
            k = pattern + "/" + stem
            pub[k] = {
                "pattern": pattern,
                "trace": trace.name,
                "sha256": sha(trace.read_bytes()),
                "commands": dict(counts),
                "last_tick": int(row["timestamp"]),
                "unit": "mW",
                "device": "HBM2 1.2Gbps BL4",
            }
            gold[k] = chips
    return pub, gold, m


def hbm_score(g, p):
    require(g.keys() == p.keys())
    return {
        pat: power_grade(
            {k: g[k] for k in g if k.startswith(pat + "/")},
            {k: p[k] for k in g if k.startswith(pat + "/")},
        )
        for pat in ("allzeros", "random")
    }


def power_run():
    pub, g, m = hbm_cases()
    scores = {}
    for model, zero, rnd in m.MODELS:
        p = {
            k: m.run_power(
                zero if r["pattern"] == "allzeros" else rnd,
                str(Path(m.HERE) / "traces" / r["trace"]),
            )
            for k, r in pub.items()
        }
        scores[model] = {"predictions_mw": p, "score": hbm_score(g, p)}
    return {"inputs": digest(pub), "measurements": digest(g), "results": scores}


def etch_split(rows):
    by = defaultdict(dict)
    lots = {}
    for r in rows:
        wafer = r["experiment_key"]
        lot = int(r["lot_number"])
        xy = int(r["X"]), int(r["Y"])
        require(lots.setdefault(wafer, lot) == lot and xy not in by[wafer])
        by[wafer][xy] = number(float(r["si_etch"]))
    require(max(w for w in lots if lots[w] <= 7) < min(w for w in lots if lots[w] > 7))
    pub = {}
    gold = {}
    for wafer, points in sorted(by.items()):
        if lots[wafer] <= 7:
            continue
        k = digest(["etch", wafer])[:20]
        obs = []
        hidden = []
        for x, y in sorted(points):
            if x * x + y * y in (0, 76000**2, 2 * 57000**2):
                obs.append([x, y, points[x, y]])
            else:
                hidden.append([x, y])
        pub[k] = {"visible": obs, "locations": hidden, "quantity": "si_etch"}
        gold[k] = [points[x, y] for x, y in hidden]
    return pub, gold


def etch_cases():
    with asset(ETCH).open() as f:
        pub, g = etch_split(csv.DictReader(f))
    require(
        len(pub) == 23
        and all(
            len(r["visible"]) == 9 and len(r["locations"]) == 80 for r in pub.values()
        )
    )
    return pub, g


def etch_grade(g, p):
    require(g and g.keys() == p.keys())
    errors = {}
    for k, ys in g.items():
        require(type(p[k]) == list and len(ys) == len(p[k]) and ys)
        errors[k] = mean(abs(y - number(a)) for y, a in zip(ys, p[k]))
    return {
        "wafers": len(g),
        "hidden": sum(map(len, g.values())),
        "mae": mean(errors.values()),
        "wafer_mae": errors,
    }


def etch_run():
    pub, g = etch_cases()
    constant = {}
    spatial = {}
    for k, r in pub.items():
        obs = r["visible"]
        constant[k] = [median(z for _, _, z in obs)] * len(g[k])

        def predict(x, y, obs=obs):
            w = [1 / ((x - i) ** 2 + (y - j) ** 2) for i, j, _ in obs]
            return sum(a * b[2] for a, b in zip(w, obs)) / sum(w)

        spatial[k] = [predict(*xy) for xy in r["locations"]]
    return {
        "inputs": digest(pub),
        "gold": digest(g),
        "lots": [8, 9, 10],
        "median": etch_grade(g, constant),
        "inverse_distance_squared": etch_grade(g, spatial),
    }


def semi():
    rows = [json.loads(l) for l in asset("semi.jsonl").read_text().splitlines()]
    require(len(rows) == len({x["id"] for x in rows}) == 167)
    return rows


def shuffle_semi(rows, seed=4007):
    pub = {}
    gold = {}
    rng = random.Random(seed)
    for n, r in enumerate(rows, 1):
        labels = sorted(r["options"])
        order = labels.copy()
        rng.shuffle(order)
        for j, perm in enumerate((order, order[::-1])):
            k = rng.randbytes(12).hex()
            pub[k] = {
                "question": r["question"],
                "options": {a: r["options"][b] for a, b in zip(labels, perm)},
            }
            gold[k] = (
                n,
                j,
                "".join(a for a, b in zip(labels, perm) if b in r["answer"]),
            )
    keys = list(pub)
    rng.shuffle(keys)
    return {k: pub[k] for k in keys}, gold


def semi_grade(g, p):
    require(p.keys() <= g.keys() and all(type(v) == str for v in p.values()))
    hits = Counter()
    for k, (n, j, s) in g.items():
        if "".join(sorted(p.get(k, ""))) == s:
            hits[n] += 1
    return {
        "items": len(g) // 2,
        "missing": len(g) - len(p),
        "correct": sum(hits.values()),
        "both": sum(v == 2 for v in hits.values()),
        "held": [19, 48, 68],
        "both_excluding_held": sum(
            v == 2 and k not in (19, 48, 68) for k, v in hits.items()
        ),
    }


def archive(html):
    raw = Path(html).read_bytes()
    require(
        sha(raw) == "f57d99a4cb6c06a6ed565bdcb641071414cf7dc2cad47da5c9862b6849173f11"
    )
    items = json.JSONDecoder().raw_decode(raw.decode().split("const data=", 1)[1])[0][
        "semi"
    ]
    answers = {r["id"]: [r["normal"], r["reversed"]] for r in items}
    require(len(answers) == len(items) == 167)
    for a, b in zip(semi(), items):
        require(a["id"] == b["id"] and "".join(sorted(a["answer"])) == b["official"])
    return {
        "html_sha256": sha(raw),
        "source": "historical report, original labels",
        "answers": answers,
        "summary": regrade_semi(answers),
    }


def regrade_semi(answers):
    g = {r["id"]: "".join(sorted(r["answer"])) for r in semi()}
    require(g.keys() == answers.keys())
    a, b = zip(*answers.values())
    return {
        "n": len(g),
        "normal": sum(a == g[k] for k, (a, b) in answers.items()),
        "reversed": sum(b == g[k] for k, (a, b) in answers.items()),
        "both": sum(a == b == g[k] for k, (a, b) in answers.items()),
        "same": sum(i == j for i, j in zip(a, b)),
    }


def latency(data, n, ticks, tck):
    hist = Counter()
    for ch in data.values():
        require(ch["num_cycles"] == ticks)
        bins = ch["read_latency"] or {}
        require(sum(bins.values()) == ch["num_reads_done"])
        hist.update({int(k): v for k, v in bins.items()})
    bw = sum(x["average_bandwidth"] for x in data.values())
    require(
        sum(hist.values()) == n and math.isclose(bw, 64 * n / ticks / tck, rel_tol=1e-6)
    )
    return {
        "reads": n,
        "mean_cycles": sum(x * y for x, y in hist.items()) / n,
        "bandwidth_GBs": bw,
        "cycles": ticks,
        "hist_sha256": digest(sorted(hist.items())),
    }


def sim_run():
    d = asset("DRAMsim3.tgz").with_suffix("")
    trials = {}
    for cfg, tck in [("HBM2_8Gb_x128", 1), ("DDR4_8Gb_x8_2400", 0.83)]:
        for step in (64, 4096, 65536):
            with tempfile.TemporaryDirectory() as t:
                f = Path(t) / "reads"
                n = 2048
                cycles = 90000
                f.write_text(
                    "".join(f"{i*step:x} READ {i}\n" for i in range(n))
                    + "0 READ 9999999\n"
                )
                subprocess.run(
                    [
                        d / "build/dramsim3main",
                        d / "configs" / (cfg + ".ini"),
                        "-c",
                        str(cycles),
                        "-o",
                        t + "/",
                        "-t",
                        f,
                    ],
                    stdout=subprocess.DEVNULL,
                    check=True,
                    timeout=30,
                )
                trials[cfg + "/" + str(step)] = latency(
                    read(Path(t) / "dramsim3.json"), n, cycles, tck
                )
    return trials


def transport(transactions, stages, n):
    data = dict(transactions)
    require(len(data) == len(transactions) == n)
    observed = defaultdict(dict)
    phases = ["BEGIN_REQ", "END_REQ", "BEGIN_RESP", "END_RESP"]
    for t, i, name in stages:
        require(i in data and name in phases and name not in observed[i])
        observed[i][name] = t
    delays = []
    for i in data:
        require(set(observed[i]) == set(phases))
        times = [observed[i][k] for k in phases]
        require(times == sorted(times) and times[0] >= 0 and times[0] < times[-1])
        delays.append(times[-1] - times[0])
    return {
        "completed": n,
        "bytes": sum(data.values()),
        "mean_ps": mean(delays),
        "p95_ps": sorted(delays)[math.ceil(n * 0.95) - 1],
        "trace_sha256": digest(stages),
    }


def sys_run():
    import re
    import sqlite3

    d = asset("DRAMSys.tgz").with_suffix("").resolve()
    results = {}
    for profile in ["hbm2", "ddr4"]:
        cfg = d / "configs" / (profile + "-example.json")
        src = read(cfg)["simulation"]["tracesetup"][0]
        n = (
            src["numRequests"]
            if src["type"] == "generator"
            else len((d / "configs" / src["name"]).read_text().splitlines())
        )
        with tempfile.TemporaryDirectory() as t:
            proc = subprocess.run(
                [d / "build/bin/DRAMSys", cfg, d / "configs"],
                cwd=t,
                capture_output=True,
                text=True,
                timeout=120,
                check=True,
            )
            f = Path(t) / (profile + "-example.tdb")
            with sqlite3.connect(f.as_uri() + "?mode=ro", uri=True) as db:
                require(db.execute("pragma integrity_check").fetchone() == ("ok",))
                meta = db.execute(
                    "select id,data_length from transactions order by id"
                ).fetchall()
                rows = db.execute(
                    "select a.timestamp,a.transaction_id,b.name from nb_transports a join phases b on a.phase_id=b.id order by a.transaction_id,a.phase_id"
                ).fetchall()
            db.close()
            report = transport(meta, rows, n)
            ticks = int(re.search(r"SimulationTicks:\s+(\d+)", proc.stdout)[1])
            bw = float(
                re.search(r"AverageBandwidthPerThread\[0\]:\s+([\d.]+)", proc.stdout)[1]
            )
            actual = report["bytes"] * 1000 / ticks
            require(abs(actual - bw) < 0.0051)
            report.update(ticks_ps=ticks, reported_GBs=bw, computed_GBs=actual)
            results[profile] = report
    return results


def command_cases(seed=9018):
    from .protocol import probes

    pub = {}
    g = {}
    rng = random.Random(seed)
    for r in probes(seed):
        key = rng.randbytes(12).hex()
        q = {k: r[k] for k in ("speed", "width", "prefix", "query", "ticks")}
        order = [0, 1, 2]
        rng.shuffle(order)
        q["ticks"] = [r["ticks"][i] for i in order]
        pub[key] = q
        g[key] = [r["expected"][i] for i in order]
    keys = list(pub)
    rng.shuffle(keys)
    return {k: pub[k] for k in keys}, g


def command_grade(g, p):
    require(p.keys() <= g.keys())
    for vals in p.values():
        require(
            type(vals) == list and len(vals) == 3 and all(type(v) == bool for v in vals)
        )
    return {
        "histories": len(g),
        "passed": sum(p.get(k) == v for k, v in g.items()),
        "missing": len(g) - len(p),
        "unsafe": sum(a and not b for k in p for a, b in zip(p[k], g[k])),
        "false_reject": sum(b and not a for k in p for a, b in zip(p[k], g[k])),
        "illegal": sum(not b for v in g.values() for b in v),
        "legal": sum(b for v in g.values() for b in v),
        "attempted_points": 3 * len(p),
        "assigned_points": 3 * len(g),
    }


def choose(rows, q):
    # Maximize bandwidth subject to all hard constraints, minimize power on ties.
    feasible = {
        k: (number(r["bw_gbytes"]), -number(r["worst_power_w"]))
        for k, r in rows.items()
        if r["capacity_gbytes"] >= q["min_GB"]
        and r["dies"] <= q["max_dies"]
        and r["worst_power_w"] <= q["max_watts"]
        and r["worst_latency_ns"] <= q["max_ns"]
    }
    top = max(feasible.values(), default=None)
    return sorted(k for k, v in feasible.items() if v == top)


def dream_run():
    import sys

    with tempfile.TemporaryDirectory() as t:
        with tarfile.open(asset("DreamRAM.tgz")) as z:
            z.extractall(t, filter="data")
        [d] = Path(t).iterdir()
        plan = read(d / "configs/mem/sweep/hbm3_just_baseline.json")
        mem = plan["memconfig"]
        mem["organization"].update(
            {"channels": [8, 16, 32], "channels per die": [2, 4, 8], "sids": [1, 2]}
        )
        mem["bank"]["subarrays"] = [8, 16, 24]
        mem["mods"]["subchannels"] = [1, 2, 4]
        save(d / "trial.json", plan)
        p = subprocess.run(
            [
                sys.executable,
                "dreamram.py",
                "-m",
                "trial.json",
                "-t",
                "configs/tech/scaled/16nm_scaled.json",
                "-o",
                "trial",
            ],
            cwd=d,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if p.returncode:
            raise RuntimeError(p.stderr[-400:])
        keys = [
            "sids",
            "channels",
            "ch_per_die",
            "subarrays",
            "subchannels",
            "capacity_gbytes",
            "dies",
            "bw_gbytes",
            "worst_power_w",
            "worst_latency_ns",
        ]
        rows = {}
        with (d / "data/trial/hbm3_trial.csv").open() as f:
            rows_csv = csv.DictReader(f)
            baseline = next(rows_csv)
            require(float(baseline["id"]) == 0)
            for row in rows_csv:
                k = digest([row[x] for x in keys[:5]])[:12]
                require(k not in rows)
                rows[k] = {x: number(float(row[x])) for x in keys}
    require(rows)
    tasks = [
        {"min_GB": c, "max_watts": w, "max_dies": 8, "max_ns": 80}
        for c in (8, 16, 32, 64)
        for w in (15, 30, 40, 60)
    ]
    return {
        "attempted": 162,
        "returned": len(rows),
        "rows": rows,
        "plan_sha256": digest(plan),
        "questions": {str(i): q for i, q in enumerate(tasks)},
    }


def design_grade(data, answers):
    require(answers.keys() <= data["questions"].keys())
    passed = unsafe = impossible = 0
    for i, q in data["questions"].items():
        keys = choose(data["rows"], q)
        impossible += not keys
        if i not in answers:
            continue
        pred = answers[i]
        require(pred in data["rows"] or pred == "infeasible")
        passed += pred in (keys or ["infeasible"])
        unsafe += pred != "infeasible" and not choose({pred: data["rows"][pred]}, q)
    return {
        "assigned": len(data["questions"]),
        "passed": passed,
        "unsafe": unsafe,
        "infeasible": impossible,
        "missing": len(data["questions"]) - len(answers),
    }

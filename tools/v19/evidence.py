"""Portable audit of shipped records. No downloads, execution of guest code or model calls."""

import csv
import json
from collections import Counter
from pathlib import Path

from v6.seal import valid
from v11.core import digest, encode, read, require, sha

from . import audit, compare, entry, field, native, panel, tasks

R = Path("results/v19")
D = Path("data/v19")


def local(data):
    plan = data["plan"]
    require(
        data["pin"] == sha(encode(plan)) and len(data["rounds"]) == plan["rounds"] == 3
    )
    require(
        len(plan["weights"]) == 3
        and plan["extra_spend"] == 0
        and plan["rankable"] is False
    )
    require(encode(data["frontier"]) == encode(dict.fromkeys(panel.VENDORS)))
    require(
        len(data["receipts"]) == 9 and all(valid(x) for x in data["receipts"].values())
    )
    require(len(plan["packets"]) == 3 and len({q for q, a in plan["packets"]}) == 3)
    require(all(valid(q) and valid(a) for q, a in plan["packets"]))
    require(all(valid(v) for v in plan["weights"].values()))
    require(all(digest(Path("tools") / k) == v for k, v in plan["sources"].items()))
    total = 0
    reports = {}
    for name in plan["weights"]:
        waves = []
        by_kind = {k: [] for k in tasks.ENGINEERING}
        for j, rounds in enumerate(data["rounds"]):
            require(
                rounds.keys() == plan["weights"].keys()
                and f"{j}/{Path(name).stem}.jsonl" in data["receipts"]
            )
            metrics = rounds[name]["metrics"]
            require(set(metrics) == set(tasks.ENGINEERING))
            hits = both = four = 0
            for k, r in metrics.items():
                require(r["n"] == 16 and r["pairs"] == len(r["hit_groups"]) == 4)
                require(all(type(v) == int and 0 <= v <= 4 for v in r["hit_groups"]))
                require(
                    r["correct"] == sum(r["hit_groups"])
                    and r["all_four"] == r["hit_groups"].count(4)
                )
                require(
                    sum(max(0, v - 2) for v in r["hit_groups"])
                    <= r["both_orders"]
                    <= sum(v // 2 for v in r["hit_groups"])
                )
                total += r["n"]
                hits += r["correct"]
                both += r["both_orders"]
                four += r["all_four"]
                by_kind[k].append(r["all_four"])
            waves.append([hits, both, four])
        reports[name] = {
            "rounds": waves,
            "answers": sum(x for x, y, z in waves),
            "both": sum(y for x, y, z in waves),
            "all_four": sum(z for x, y, z in waves),
            "by_kind": by_kind,
        }
    require(data["decisions"] == total == 720 and 0 < data["unique_inputs"] <= 120)
    return {
        "decisions": total,
        "models": reports,
        "unique_inputs": data["unique_inputs"],
        "frontier": data["frontier"],
        "independent_providers": 0,
        "rankable": False,
    }


def same(key, actual):
    if encode(actual) != encode(read(R / (key + ".json"))):
        raise ValueError("Mismatch in " + key)


def summary():
    from . import reserve

    reserve.validate(read(R / "reserve.json"))
    with (D / "review.csv").open(encoding="utf-8-sig") as f:
        table = list(csv.DictReader(f))
    require(len({r["id"] for r in table}) == len(table) == 191)
    with (D / "formulas-45.csv").open(encoding="utf-8-sig") as f:
        families = list(csv.DictReader(f))
    require(
        {r["公式族"] for r in families} == set(entry.quant.RULES)
        and len(families) == 45
    )
    controls = read(R / "controls.json")
    require(
        controls["historical"]
        == {"ddr": 24, "chain": 54, "bank": 48, "state": 32, "circuit": 12}
    )
    ref = read(R / "reference.json")
    require(ref["program"] == digest(audit.PROGRAM) and valid(ref["answer_sha256"]))
    require(
        encode(ref["metrics"]) == encode(controls["challenge"]["metrics"])
        and ref["rankable"] is False
    )
    require(not audit.gaps(entry.material("challenge")))
    initial = audit.gaps(entry.material("challenge", False))
    require(initial == ["eco"])
    for split in tasks.SPLITS:
        card = controls[split]
        require(all(r["complete"] == r["pairs"] for r in card["metrics"].values()))
        require(all(not r["complete"] for r in card["no_witness"].values()))
        require(
            all(
                2 * r["key_ceiling"] == r["n"]
                and r["opposite_pairs_solvable"] == 0
                and r["stable"]
                for r in card["attacks"].values()
            )
        )
    archive = read(R / "archives.json")
    require(
        archive["cases"] == 14
        and len(archive["tree_matches"]) == 14
        and all(archive["tree_matches"])
        and valid(archive["prompt_sha256"])
    )
    contrast = read(R / "polarity.json")
    require(
        contrast["posthoc"] is True
        and contrast["rankable"] is False
        and contrast["source"] == digest(R / "local.json")
    )
    require(
        contrast["records"].keys() == read(R / "local.json")["plan"]["weights"].keys()
    )
    require(all(len(v) == 3 for v in contrast["records"].values()))
    require(
        all(
            r["a"] == 80
            and 0 < r["min"] <= r["max"]
            and 0 <= r["directed"] <= 40
            and 0 <= r["ordered"] <= 20
            for v in contrast["records"].values()
            for r in v
        )
    )
    n = read(R / "native.json")
    require(
        n["theory"] == {"eco": 48, "repair": 40, "screen": 40}
        and n["ram"]["atomic"] == 156
        and n["rtl"]["dv"] == 48
        and n["sta"]["changed"] == 30
    )
    return {
        "version": "0.19.0",
        "origins": dict(Counter(r["use19"][0] for r in table)),
        "current_suites": {
            "foundation": "admission",
            "theory": "diagnostic",
            "engineering": "diagnostic",
            "field": "controlled_pending",
        },
        "dev": controls["dev"]["n"],
        "challenge": controls["challenge"]["n"],
        "local_first_option_count": 720,
        "reference_pairs": sum(r["complete"] for r in ref["metrics"].values()),
        "first_cut_missed": initial,
        "shortcut_ceiling": controls["challenge"]["attacks"],
        "native": n,
        "repair14": "14 prompt exports only; isolated Linux candidate tests not verified",
        "local": local(read(R / "local.json")),
        "contrasts": compare.contrast(local(read(R / "local.json"))),
        "enterprise": "pending",
        "production_authority": False,
        "jedec_coverage": None,
        "rankable": False,
    }


def manifest():
    paths = [
        p
        for folder in (D, R, Path("tools/v19"))
        for p in folder.iterdir()
        if p.is_file() and p.name != "manifest.json"
    ]
    paths += list(Path("tests").glob("test_v19*.py")) + [
        Path(s)
        for s in [
            "tools/judge.py",
            "data/dram72.jsonl",
            "tools/repairs.py",
            "tools/v4/quant.py",
            "tools/v18/arms.py",
            "tools/v17/cohort.py",
            "tools/v16/field_control.py",
            "tools/v4/decision.py",
            "tools/v16/engineering.py",
            "tools/bench7.py",
            "tools/v4/panel.py",
            "tools/v11/core.py",
            "tools/v10/core.py",
        ]
    ]
    return {str(p): digest(p) for p in sorted(paths)}


def verify():
    same("manifest", manifest())
    same("controls", audit.controls())
    same("field", field.status())
    same("scope", native.boundaries())
    same("summary", summary())
    return {
        "version": "0.19.0",
        "verified_files": len(manifest()),
        "enterprise": "pending",
        "rankable": False,
    }


def store():
    for k, fn in [("summary", summary), ("manifest", manifest)]:
        (R / (k + ".json")).write_text(
            json.dumps(fn(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        )

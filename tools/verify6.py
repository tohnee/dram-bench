"""Offline verification from project root. Optional native DDR5 replay."""

from pathlib import Path
import tempfile, json, hashlib, sys
from v6 import ddr, paired, seal, link, debug
from v6.ddr import R, D
from v6.seal import read, require


def index():
    paths = [
        f
        for d in (R, D, Path("tools/v6"))
        for f in d.glob("*")
        if f.is_file() and f.name != "checksums.json"
    ]
    paths += list(Path("tests").glob("*_v6.py")) + [
        Path("web/v6.html"),
        Path("tools/verify6.py"),
        Path("tools/weights.py"),
        Path("vendor/secom.zip"),
        Path("results/v5/dram-native.json"),
        Path("results/v5/ramulator.json"),
    ]
    return {str(f): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(paths)}


def audit(native=False):
    require(index() == read(R / "checksums.json"))
    batch = read(R / "ddr.json")
    require(batch["standard_coverage"] is None and len(batch["rows"]) == 52)
    for row, src in zip(batch["rows"], ddr.cases(), strict=True):
        require(all(row[k] == v for k, v in src.items()))
        require(row["ramulator"] == row["icarus"] == src["expected"])
        require(row["plus_one"] == [False, False, True])
        require(
            row["minus_one"]
            == ([False, True, True] if src["masked"] else [True, True, True])
        )
        require(row["killed"] == (not src["masked"]))
        require(
            row["witness_sha256"]
            == ddr.digest(
                [
                    row[k]
                    for k in (
                        "prefix",
                        "query",
                        "ticks",
                        "ramulator",
                        "icarus",
                        "minus_one",
                        "plus_one",
                    )
                ]
            )
        )
    with tempfile.TemporaryDirectory() as t:
        require(link.evidence(Path(t) / "scope") == read(R / "evidence.json"))
    if native:
        require(ddr.run() == batch)
        require(debug.smoke() == read(R / "debug.json"))
        x = debug.variants(617)
        require(ddr.native(x) == ddr.simulate(x) == [v["expected"] for v in x])
    require(read(D / "disputes.json") == seal.queue())
    repo = read(R / "repo.json")
    require(
        repo.keys() == read(D / "litedram.json").keys()
        and all(
            not x["before"]["passed"] and x["after"]["passed"] for x in repo.values()
        )
    )
    require(
        not repo["481"]["before_feature"]["passed"]
        and repo["481"]["after_feature"]["passed"]
    )
    require(
        read(R / "closure.json")["verification"]["passed"]
        and read(R / "recovery.json")["verified_versions"] == 3
    )
    raw = read(R / "paired.json")
    require(
        {k: len(v) for k, v in raw["rows"].items()}
        == dict(ddr=104, smartmem=21, secom=22)
    )
    require(
        len({m["input_sha256"] for m in raw["models"]}) == 1
        and [m["weights"] for m in raw["models"]] == [x[2] for x in paired.MODELS]
    )
    stats = paired.analyze(raw)
    require(stats == read(R / "stats.json"))
    checks = read(R / "ef.json")["checks"]
    require({r["suite"] for r in checks} == set(stats["tracks"]))
    for check in checks:
        tab = stats["tracks"][check["suite"]]
        require(
            tab["pairs"] == check["n"]
            and check["scores"]
            == {
                m["model"]: round(100 * (metrics["both"] / tab["pairs"]), 2)
                for m, metrics in zip(raw["models"], tab["models"], strict=True)
            }
        )
    require(read(R / "dpb.json")["validated"])
    return dict(
        native_ddr=native,
        local_cells=52,
        mutants_detected=102,
        mutants_total=104,
        unresolved=len(seal.queue()),
        model_calls=882,
        independent_pair_target=stats["power"]["independent_pairs"],
        jedec_coverage=None,
        internal_events=0,
        production_authorized=False,
    )


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--native"], ["--index"]):
        raise SystemExit("use --index only when maintaining evidence")
    if sys.argv[1:] == ["--index"]:
        (R / "checksums.json").write_text(json.dumps(index(), indent=2) + "\n")
    print(json.dumps(audit(sys.argv[1:] == ["--native"]), indent=2))

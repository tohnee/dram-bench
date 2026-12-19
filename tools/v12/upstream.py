"""v0.12 public-source replay. Acquisition is opt-in and kept out of Git."""

import argparse
import csv
from pathlib import Path

from v9.assets import check, fetch
from v11.core import digest, output, read, require

from v12 import upstream_pcb as pcb
from v12 import upstream_scan as scan
from v12 import upstream_wave as wave

V = Path("vault/v12/upstream")
LOCK = Path("data/v12/upstream-assets.json")
RESULT = Path("results/v12/upstream.json")
CSV = Path("data/v12/upstream.csv")


def fig7():
    # PerfReasoning Fig. 7. Restricted to these two tiled GEMMs. Observed order
    # permits Output to stay resident across the K reduction in both examples.
    rows = []
    for m, k, n, a, b in [
        (128, 4, 4096, 570425344, 541184),
        (2048, 16, 1, 68769808384, 34832),
    ]:
        inputs = 4096**2 * (4096 // n)
        weights = 4096**2 * (4096 // m)
        outputs = 4096**2
        capacity = m * k + k * n + m * n
        prediction = [inputs + weights + outputs, capacity]
        rows.append(
            {
                "tile_mkn": [m, k, n],
                "published": [a, b],
                "prediction": prediction,
                "exact": prediction == [a, b],
            }
        )
    return {
        "scope": "one published illustration, not a PerfReasoning suite run",
        "columns": ["accesses", "bufsize"],
        "mappings": rows,
    }


def assets():
    d = read(LOCK)
    require(
        len(d) == 56
        and d["Rocket.zip"]["sha256"] == scan.PIN
        and d["waveformqa_vcds.zip"]["sha256"] == wave.PIN
    )
    for key, item in d.items():
        require(
            not Path(key).is_absolute()
            and ".." not in Path(key).parts
            and item["url"].startswith("https://")
        )
    return d


def replay():
    for key, item in assets().items():
        check(V / key, item)
    return {
        "manifest_sha256": digest(LOCK),
        "B035": scan.replay(V / "Rocket.zip"),
        "B049": fig7(),
        "B051": wave.replay(V / "waveformqa_vcds.zip"),
        "B097": pcb.replay(V / "pcb"),
        "synthetic_ready": wave.backpressure(),
    }


def verify():
    from v11.evidence import inventory

    with CSV.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    require([r["id"] for r in rows] == inventory()["pending_p1"])
    require(
        [r["id"] for r in rows if r["mode12"] != "待接入"] == ["B035", "B051", "B097"]
    )
    require(all(Path(r["evidence12"]).is_file() for r in rows))
    d = read(RESULT)
    require(d["manifest_sha256"] == digest(LOCK) and len(assets()) == 56)
    require(d["B049"] == fig7() and all(x["exact"] for x in d["B049"]["mappings"]))
    s = d["B035"]
    require(s["sdc"]["memory_pins"] == 283 and not s["sdc"]["baseline_errors"])
    require(all(s["sdc"][k] for k in ["drop", "swap", "out_of_range"]))
    require(
        len(s["modules"]) == 28
        and sum(a["bits"] for a in s["modules"].values()) == 5184
    )
    require(
        s["injected"] == s["combined"] == 112
        and s["functional_only"] == s["scan_only"] == 56
    )
    for row in s["modules"].values():
        require(row["errors"] == [[0, 0], [1, 0], [1, 0], [0, 1], [0, 1]])
    w = list(d["B051"]["traces"].values())
    require(
        len(w) == 2
        and all(
            a["windows"] == a["exact"] == a["ignore_ready"] == len(a["expected"]) == 32
            for a in w
        )
    )
    require(
        sum(a["wrong_edge"] for a in w) == 31
        and d["synthetic_ready"] == wave.backpressure()
    )
    require([r["detected"] for r in d["synthetic_ready"]] == [False, True, True, True])
    p = d["B097"]
    hist = list(p["history"].values())
    require(len(hist) == p["boards"] == p["scored"] == 48 and p["disagreements"] == 0)
    for row in hist:
        require(
            {k for k in row["gates"]} == {"R1", "R2", "R5"}
            and not row["missing"]
            and not row["disagree"]
        )
        require(
            all(v == (k not in row["upstream_failed"]) for k, v in row["gates"].items())
        )
    require(sum(all(r["gates"].values()) for r in hist) == p["all_three"] == 17)
    require(sum(r["upstream_pass"] for r in hist) == p["upstream_pass"] == 10)
    return {"reviewed": len(rows), "partial": 3, "pending": 8}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--fetch", action="store_true")
    g.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if args.fetch:
        for key, item in assets().items():
            fetch(V / key, item)
            check(V / key, item)
    elif args.verify:
        output(verify())
    else:
        output(replay())


if __name__ == "__main__":
    main()

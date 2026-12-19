"""Standard-library verification of released aggregates. Full label reconstruction is a separate opt-in."""

import argparse, math, statistics as st
from collections import Counter
from pathlib import Path
from v6.seal import require, read, valid, sha, encode
from v9 import catalog, checks, challenge, pairs, pilot, stress, controller
from weights import MODELS

D = Path("data/v9")
R = Path("results/v9")
LOCK = R / "manifest.json"


def integrity():
    return {
        str(p): sha(p.read_bytes())
        for root in (D, R, Path("tools/v9"))
        for p in sorted(root.iterdir())
        if p.is_file() and p != LOCK and p.suffix in (".py", ".csv", ".txt", ".json")
    }


def controller_cases():
    obs = read(R / "controller.json")
    spec = read(pilot.PLAN)["tasks"]["controller"]
    parts = spec["info"]
    keys = parts["keys"]
    dev = parts["dev"]
    require(
        len(obs) == 26
        and len(dev) == 9
        and len(keys) == 14
        and len(parts["excluded"]) == 3
    )
    require(set(dev + keys + parts["excluded"]) == set(obs))
    require(keys[-2:] == ["decode-413", "decode-971"])
    h = {k: r["sha256"] for k, r in obs.items()}
    require(len({h[k] for k in dev + keys}) == 23 == len(set(h.values())))
    for name, r in obs.items():
        require(
            r["repeat"] == 2
            and set(r["policies"]) == set(controller.POLICY)
            and valid(h[name])
        )
        synthetic = name.startswith("decode-")
        require(r["upstream"] is None if synthetic else valid(r["upstream"]))
        for v in r["policies"].values():
            require(
                all(type(i) == int and i >= 0 for i in v.values()) and v["cycles"] > 0
            )
            require(
                (v["reads"], v["writes"]) == (2912256, 1024)
                if synthetic
                else v["reads"] + v["writes"] == 100000
            )
    return [
        [obs[k]["policies"][p]["cycles"] for p in controller.POLICY]
        for k in keys + keys[:12]
    ]


def receipt(raw, plan):
    require(raw["manifest"] == sha(plan.read_bytes()))
    slots = raw["providers"]
    require(
        set(slots) == set(pilot.trial.WIRES)
        and all(v is None for k, v in slots.items() if k != "OpenAI")
    )
    return slots["OpenAI"]


def response(r):
    require(valid(r["response_sha256"]) and valid(r["source_hash"]))
    require(0 < r["tokens"] <= 64000 and 0 < r["seconds"] <= 240 and "text" not in r)


def verify():
    from v9 import discrimination

    require(discrimination.review() == read(R / "discrimination.json"))
    require(discrimination.ledger() == (R / "case-loss.csv").read_text())
    rows = list(catalog.rows())
    require(catalog.TABLE.read_text() == catalog.ledger())
    require(all(not r["evidence09"] or Path(r["evidence09"]).is_file() for r in rows))
    assets = read(D / "assets.json")
    require(
        len(assets) == 24
        and all(
            valid(a["sha256"]) and a["url"].startswith("https://") and a["size"] > 0
            for a in assets.values()
        )
    )
    rtl = read(R / "rtl.json")
    require(
        set(rtl)
        == {"golden", "bank_alias", "read_invert", "write_invert", "write_mask"}
    )
    for k, v in rtl.items():
        matched = {key: point["passed"] for key, point in v["observed"].items()}
        require(len(matched) == 4 and matched == v["upstream"])
        require(all(matched.values()) == (k == "golden"))
    fv = read(R / "fv.json")
    require({int(i) for i, v in fv.items() if v["quarantined"]} == {67, 68, 69})
    require(
        fv["69"]["mismatch"] == 96
        and all(v["mismatch"] == 0 for v in fv.values() if not v["quarantined"])
    )
    spec = read(R / "spec.json")
    require(len(spec["cases"]) == 6 and spec["unit_pass"] == 33)
    for c in spec["cases"].values():
        require(len(c["points"]) == 5)
        for a in c["points"].values():
            require(math.ceil(a["ns"] * c["mhz"] / 1000) == a["upstream"] == a["ceil"])
    sram = read(R / "sram.json")
    require(sum(sram["test_pass"].values()) == 15 and sram["physical_signoff"] is None)
    demo = read(R / "wafer_demo.json")
    require(
        demo["lookup_correct"] == 4 * demo["images"] == 36
        and demo["generalization"] is None
    )
    require(checks.examples() == read(R / "checks.json"))
    p = read(pilot.PLAN)
    require(
        not p["comparative_ranking"]
        and p["enterprise"] == "pending"
        and p["budget"] == pilot.trial.BUDGET
    )
    trial = receipt(read(R / "pilot.json"), pilot.PLAN)
    require(set(trial) == set(pilot.TASKS))
    for k, row in trial.items():
        response(row)
        t = p["tasks"][k]
        require(
            t["prompt_hash"] == sha((challenge.HEADER + challenge.PROMPTS[k]).encode())
        )
        if k == "etch":
            require(row["status"] == "invalid_or_unstable" and "metrics" not in row)
            continue
        require(row["status"] == "ok" and len(row["predictions"]) == t["n"])
        if k == "cmp":
            require(t["info"]["held_wafers"] == 268 and t["n"] == 277)
            continue
        if k == "repair":
            a, y, _, _ = challenge.prepare(k)
        else:
            a, y = None, controller_cases()
        require(sha(encode(y)) == t["target_hash"])
        require(challenge.score(k, a, y, row["predictions"]) == row["metrics"])
    latency = read(R / "latency.json")
    split = p["tasks"]["controller"]["info"]
    require(
        set(latency) == set(split["dev"] + split["keys"][:12])
        and len({i["window"] for i in latency.values()}) == 21
    )
    require(
        all(
            r[k]["n"] == 4096
            and valid(r[k]["record_sha256"])
            and r[k]["drained"] >= 4096
            for k in ("base", "open_xor")
            for r in latency.values()
        )
    )
    diag = read(R / "diagnostic.json")
    require(diag["post_hoc"] and diag["source_hash"] == trial["etch"]["source_hash"])
    require(
        "metrics" not in diag["ms"]["50"]
        and diag["ms"]["250"]["prefix_counts"] == [325, 325]
    )
    ci = read(R / "intervals.json")
    for k, m, c, v in [
        ("cmp", trial["cmp"], "stage_median", "mae"),
        ("etch", diag["ms"]["250"], "knn5", "ap"),
    ]:
        require(
            math.isclose(
                ci[k]["delta"], m["metrics"][v] - p["tasks"][k]["controls"][c][v]
            )
        )
        require(ci[k]["valid"] == ci[k]["draws"] == 2000 and ci[k]["post_hoc"])
    study = read(stress.LOCK)
    require(stress.contract().items() <= study.items())
    a = list(stress.cases())
    best = [v["best"] for v in study["optima"]]
    require(
        all(
            stress.outcome(x, r["witness"]) == r["best"]
            for x, r in zip(a, study["optima"], strict=True)
        )
    )
    require(study["start"] == stress.grade(a, best, [x["start"] for x in a]))
    expansion = receipt(read(stress.OUT), stress.LOCK)
    response(expansion)
    require(
        expansion["status"] == "ok"
        and expansion["metrics"] == stress.grade(a, best, expansion["plans"])
    )
    local = read(R / "local.json")
    require(set(local["profiles"]) == set(split["keys"][:12]))
    questions, gold = pairs.questions(local["profiles"])
    require(len(questions) == 84 and len(local["local"]) == 3)
    for name, _, digest in MODELS:
        record = local["local"][name]
        require(
            record["info"]["weights"] == digest
            and record["info"]["input_sha256"] == sha(encode(questions))
        )
        require(record["summary"] == pairs.grade(gold, record["answers"]))
    reserve = read(D / "reserve.json")
    require(
        reserve["status_at_creation"] == "unissued"
        and reserve["n"] == 24
        and valid(reserve["packet_sha256"])
    )
    require(reserve["prompt"] == study["prompt"] and "inputs" not in reserve)
    return dict(
        priorities=dict(Counter(r["priority"] for r in rows)),
        modes=dict(Counter(r["mode09"] for r in rows)),
        reviewed=len(rows),
        unique_links=len(set(r["source"] for r in rows)),
        enterprise="pending",
        rankable=False,
        stress=expansion["metrics"],
        calibration={k: r.get("metrics", r["status"]) for k, r in trial.items()},
        latency_held_mae={
            k: {
                ctrl: st.mean(latency[n][k][ctrl]["mae"] for n in split["keys"][:12])
                for ctrl in ("constant64", "last_completed")
            }
            for k in ("base", "open_xor")
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", action="store_true")
    if parser.parse_args().manifest:
        verify()
        print(pilot.dump(integrity()), end="")
    else:
        require(integrity() == read(LOCK))
        print(pilot.dump(verify()), end="")

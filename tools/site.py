"""Build a single offline-capable HTML file, without credentials or private runs."""

import hashlib
import csv
import json

from export import jobs, root


def load(f):
    return json.loads((root / f).read_text())


def main():
    local = load("results/local.json")
    qa = {}
    for r in local["runs"]:
        name = r["meta"]["model"]
        f = root / "results/predictions" / r["profile"] / (name + ".jsonl")
        qa.setdefault(r["profile"], {})[name] = {
            t["id"]: t["output"] for t in map(json.loads, f.read_text().splitlines())
        }
    prompts = {
        s: {t["id"]: t["prompt"] for t in jobs(s)}
        for s in ["pilot", "dram72", "sample"]
    }
    assets = [
        dict(
            key=x["key"],
            origin=x["origin"],
            revision=x["revision"],
            size=sum(p["size"] for p in x["files"]),
            count=len(x["files"]),
        )
        for x in load("data/sources.lock.json")
    ]
    frontier = []
    for record in load("results/v2/max.json")["scores"]:
        suite = record["suite"]
        run = load("results/v2/" + suite + ".json")
        if suite not in prompts:
            if suite == "repair14":
                raw = (root / "data/v2/repair-prompts.jsonl").read_text()
                prompts[suite] = {
                    v["id"]: v["prompt"] for v in map(json.loads, raw.splitlines())
                }
            else:
                prompts[suite] = {t["id"]: t["prompt"] for t in jobs(suite)}
        text = "".join(
            json.dumps({"id": k, "prompt": v}, ensure_ascii=False) + "\n"
            for k, v in prompts[suite].items()
        )
        assert hashlib.sha256(text.encode()).hexdigest() == run["meta"]["dataset_hash"]
        a = root / ("results/v2/answers/" + suite + ".jsonl")
        assert hashlib.sha256(a.read_bytes()).hexdigest() == run["answer_sha256"]
        answers = {t["id"]: t for t in map(json.loads, a.read_text().splitlines())}
        items = [
            [
                t["id"],
                t["group"],
                t["state"],
                answers[t["id"]]["output"],
                run.get("execution", {}).get(t["id"], {}),
                answers[t["id"]]["batch"],
            ]
            for t in run["items"]
            if t["track"] == record["track"]
        ]
        assert (
            len(items) == record["tasks"]
            and sum(x[2] == "pass" for x in items) == record["passed"]
        )
        frontier.append(dict(**record, items=items))
    extra = load("data/v2/sources.json")
    for origin in sorted(set(x["origin"] for x in extra)):
        files = [x for x in extra if x["origin"] == origin]
        versions = set(x["revision"] for x in files)
        assets.append(
            dict(
                key="v2/" + files[0]["key"],
                origin=origin,
                revision=files[0]["revision"]
                if len(versions) == 1
                else str(len(versions)) + " versions",
                size=sum(x["size"] for x in files),
                count=len(files),
            )
        )
    from v3.engine import validate

    with (root / "results/v3/comparisons.csv").open(encoding="utf-8-sig") as f:
        comps = list(csv.DictReader(f))
    from v4 import panel
    from dramcheck import published
    import os

    v4 = published()
    items, _ = panel.collect(panel.SEED)
    prompts4 = {}
    prefix4 = {}
    for row in v4["summary"]:
        f = row["family"]
        prefix4[f] = os.path.commonprefix(
            [x["prompt"] for _, _, x in items.values() if x["family"] == f]
        )
    for obj in v4["items"]:
        ans = load("results/v4/answers/" + obj["batch"] + ".json")
        text = items[obj["id"]][2]["prompt"]
        prompts4[obj["id"]] = dict(
            prompt=text[len(prefix4[obj["family"]]) :], answer=ans[obj["submission_id"]]
        )
    numeric = load("results/v4/numeric.json")
    public5 = load("results/v5/regrade.json")
    for item in public5["results"].values():
        item["items"] = [[x["id"], x["family"], x["cluster"]] for x in item["items"]]
    net = load("results/v5/dram-native.json")
    net["rows"] = [r for r in net["rows"] if r["id"] in net["disagreements"]]
    payload = dict(
        review5=dict(spec=load("data/v5/standards.json"), external=load("data/v5/external.json"),
                     ram=load("results/v5/ramulator.json"), net=net, pilot=public5,
                     dv=load("results/v5/submission.json"), si=load("results/v5/silicon.json")["by_stage"]),
        prompts4=prompts4,
        prefix4=prefix4,
        trial4=v4,
        history4=load("results/v4/history.json"),
        transfer=load("results/v4/transfer.json"),
        ctrl4=load("results/v4/controls.json"),
        num4={k: numeric[k] for k in ["main", "en_translation"]},
        engineering=validate(),
        comparisons=comps,
        frontier=frontier,
        v2=load("results/v2/inventory.json"),
        repair=load("results/repair.json"),
        local=local,
        qa=qa,
        prompts=prompts,
        assets=assets,
        models=[t["meta"] for t in local["runs"][:3]],
        targets=load("configs/models.json"),
        ref=load("results/reference.json"),
        inventory=load("results/inventory.json"),
    )
    src = (
        (root / "web/template.html")
        .read_text()
        .replace(
            "__ENGCSS__",
            (root / "web/engineering.css").read_text()
            + (root / "web/evidence.css").read_text()
            + (root / "web/standards.css").read_text(),
        )
        .replace(
            "__JS__",
            (root / "web/app.js")
            .read_text()
            .replace(
                "/* ENGINEERING */",
                (root / "web/engineering.js").read_text()
                + (root / "web/evidence.js").read_text()
                + (root / "web/standards.js").read_text(),
            )
            .replace("/* FRONT */", (root / "web/frontier.js").read_text()),
        )
        .replace(
            "__PAYLOAD__",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace(
                "<", "\\u003c"
            ),
        )
    )
    (root / "web/index.html").write_text(src)


if __name__ == "__main__":
    main()

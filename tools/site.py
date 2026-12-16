"""Build a single offline-capable HTML file, without credentials or private runs."""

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
    payload = dict(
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
        .replace("__JS__", (root / "web/app.js").read_text())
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

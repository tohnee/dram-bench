"""Keep the six immediate priorities distinct from related controls and method-only replications."""

from pathlib import Path
import csv, io, json, re
from v9.survey import catalog, V
from v6.seal import require, sha

ROOT = Path("data/v9")
TABLE = ROOT / "review.csv"
EVIDENCE = {
    "B019": ("上游子集回放", "rtl"),
    "B028": ("上游子集改判", "fv"),
    "B067": ("方法参照", "latency"),
    "B068": ("方法参照", "controller"),
    "B078": ("数据派生", "controller"),
    "B079": ("上游工具", "spec"),
    "B080": ("上游工具", "sram"),
    "B112": ("示例审查", "wafer_demo"),
    "B118": ("数据派生", "pilot"),
    "B120": ("数据派生", "pilot"),
}


def snapshot():
    entries = []
    for r in catalog():
        key = r["id"]
        meta = json.loads((V / (key + ".json")).read_text())
        require(
            meta["id"] == key
            and meta["ok"]
            and meta["sha256"]
            == sha((V / ("B060" if key == "B061" else key)).read_bytes())
        )
        entries.append(meta)
    return entries


def rows():
    entries = json.loads((ROOT / "sources.json").read_bytes())
    items = catalog()
    decisions = (ROOT / "decisions.txt").read_text().splitlines()
    require(len(entries) == len(items) == len(decisions) == 102)
    require(len({r["url"] for r in items}) == 101)
    for row, meta, decision in zip(items, entries, decisions):
        num, priority, area, value, gate = decision.split("|")
        key = row["id"]
        require(
            key == meta["id"] == "B" + num
            and priority in ("P0", "P1", "P2", "P3")
            and value
            and gate
        )
        require(
            meta["ok"]
            and meta["http"] == 200
            and re.fullmatch("[0-9a-f]{64}", meta["sha256"])
        )
        require(meta["url"] == row["url"].replace("arxiv.org/pdf/", "arxiv.org/abs/"))
        how, proof = EVIDENCE.get(key, ("待接入", ""))
        require(priority != "P0" or (proof and how != "方法参照"))
        yield dict(
            id=key,
            name=row["name"],
            type=row["type"],
            page=row["page"],
            priority=priority,
            area=area,
            mode09=how,
            value=value,
            limit_or_next=gate,
            evidence09=f"results/v9/{proof}.json" if proof else "",
            source=row["url"],
            checked=meta["url"],
            utc=meta["utc"],
            http=meta["http"],
            source_sha256=meta["sha256"],
            title=meta["title"],
        )


def ledger():
    stream = io.StringIO()
    data = list(rows())
    w = csv.DictWriter(stream, list(data[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(data)
    return "\ufeff" + stream.getvalue()


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--snapshot", action="store_true")
    if p.parse_args().snapshot:
        print(json.dumps(snapshot(), ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(ledger(), end="")

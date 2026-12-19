"""Build the offline v0.7 overview from the frozen receipts and attachment inventory."""

import csv
import json
from pathlib import Path

from .external import R, read, require

EVIDENCE = {
    "B014": "cvdp",
    "B024": "hwe-907",
    "B058": "circuits",
    "B065": "drampy",
    "B070": "drampy",
    "B071": "ddr",
    "B072": "dramsys",
    "B074": "power",
    "B076": "dream",
    "B077": "sim",
    "B106": "micius",
    "B119": "etch",
    "B123": "semi",
}
PAGE = Path("web/v7.html")


def check(rows):
    require([r["id"] for r in rows] == [f"B{n:03d}" for n in range(1, 130)])
    for row in rows:
        k = row["id"]
        if k not in EVIDENCE:
            require(not row["result"] and row["v07"] == "沿用审查状态")
            continue
        receipt = R / (EVIDENCE[k] + ".json")
        require(row["result"] == str(receipt) and receipt.is_file())
        require(row["v07"] != "沿用审查状态" and row["execution"] and row["boundary"])
    require(all((R / f"hwe-{i}.json").is_file() for i in (2420, 4625)))


def catalog():
    with Path("data/v7/catalog.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    check(rows)
    return rows


def render():
    data = {"catalog": catalog()}
    for group in ("balanced", "pilot"):
        data[group] = read(R / group / "report.json")["scores"]
    payload = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).replace("<", r"\u003c")
    template = Path(__file__).with_name("dashboard.html").read_text()
    require(template.count("__PAYLOAD__") == 1)
    return template.replace("__PAYLOAD__", payload)


if __name__ == "__main__":
    PAGE.write_text(render())

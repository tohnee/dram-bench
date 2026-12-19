"""Record the public landing pages separately from execution evidence. Optional network step."""

import csv
import datetime as dt
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

V = Path("vault/v9/audit")
REF = Path("data/v7/catalog.csv")


def catalog():
    with REF.open(encoding="utf-8-sig") as f:
        return [
            r
            for r in csv.DictReader(f)
            if r["v06"] == "未见接入" and r["v07"] == "沿用审查状态"
        ]


def acquire(row):
    import requests
    from bs4 import BeautifulSoup
    from io import BytesIO

    out = V / (row["id"] + ".json")
    if out.exists() and json.loads(out.read_text()).get("ok"):
        return
    url = row["url"].replace("arxiv.org/pdf/", "arxiv.org/abs/")
    info = {
        "id": row["id"],
        "url": url,
        "utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "ok": False,
    }
    try:
        response = requests.get(
            url,
            timeout=24,
            headers={"User-Agent": "DRAM-Bench/0.9 reference catalog audit"},
        )
        info["http"] = response.status_code
        response.raise_for_status()
        b = response.content
        info["sha256"] = hashlib.sha256(b).hexdigest()
        (V / row["id"]).write_bytes(b)
        if b.startswith(b"%PDF"):
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(b))
            txt = " ".join(p.extract_text() or "" for p in reader.pages)
            title = (reader.metadata or {}).get("/Title") or txt[:125]
        else:
            dom = BeautifulSoup(b, "html.parser")
            title = dom.title.get_text(" ", strip=True) if dom.title else ""
            txt = (dom.select_one("blockquote.abstract") or dom).get_text(
                " ", strip=True
            )
        txt = " ".join(txt.split())
        (V / (row["id"] + ".txt")).write_text(txt)
        info["title"] = " ".join(title.split())[:180] or txt[:75]
        info["ok"] = len(txt) > 160 and not any(
            s in info["title"].lower()
            for s in ("just a moment", "access denied", "captcha", "not found")
        )
    except Exception as e:
        info["error"] = type(e).__name__
    out.write_text(json.dumps(info, ensure_ascii=False))
    print(
        row["id"], info.get("http"), info["ok"], info.get("title", "")[:70], flush=True
    )


def series(data, pause):
    seen = {}
    for row in data:
        if row["url"] in seen:
            src = seen[row["url"]]
            meta = json.loads((V / (src + ".json")).read_text())
            (V / (row["id"] + ".json")).write_text(
                json.dumps(dict(meta, id=row["id"]), ensure_ascii=False)
            )
            continue
        acquire(row)
        seen[row["url"]] = row["id"]
        time.sleep(pause)


if __name__ == "__main__":
    V.mkdir(parents=True, exist_ok=True)
    data = catalog()
    with ThreadPoolExecutor(max_workers=2) as pool:
        other = pool.submit(
            series, [r for r in data if "arxiv.org" not in r["url"]], 0.6
        )
        series([r for r in data if "arxiv.org" in r["url"]], 3.1)
        other.result()

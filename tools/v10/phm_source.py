"""Optional public PHM 2018 dataset acquisition. Save archives only. Never execute remote contents."""

import concurrent.futures
import hashlib
import time
from pathlib import Path

V = Path("vault/v10")
SOURCE = "15Jx9Scq9FqpIGn8jbAQB_lcHSXvIoPzb"
URL = "https://drive.usercontent.google.com/download"
SIZE = 5357121884
BLOCK = 32 * 1024**2
ARCHIVE = V / "phm18.tar.gz"


def download():
    import requests
    from bs4 import BeautifulSoup

    V.mkdir(exist_ok=True, parents=True)
    if ARCHIVE.exists():
        return
    temp = V / "ranges"
    temp.mkdir(exist_ok=True)
    r = requests.get(
        "https://drive.google.com/uc",
        params={"export": "download", "id": SOURCE},
        stream=True,
        timeout=30,
    )
    r.raise_for_status()
    params = {"export": "download", "id": SOURCE}
    if "text/html" in r.headers.get("Content-Type", ""):
        dom = BeautifulSoup(r.content, "html.parser")
        if dom.form is None or dom.form.get("action") != URL:
            raise ValueError("upstream form changed")
        fields = {i.get("name"): i.get("value") for i in dom.select("input[name]")}
        if fields.get("id") != SOURCE:
            raise ValueError("dataset ID")
        params.update({k: fields[k] for k in ("confirm", "uuid") if k in fields})
    r.close()

    def piece(a):
        b = min(SIZE, a + BLOCK) - 1
        p = temp / str(a)
        if p.exists() and p.stat().st_size == b - a + 1:
            return
        for j in range(4):
            try:
                with requests.get(
                    URL,
                    params=params,
                    headers={"Range": f"bytes={a}-{b}"},
                    stream=True,
                    timeout=(18, 120),
                ) as res:
                    if (
                        res.status_code != 206
                        or res.headers.get("Content-Range") != f"bytes {a}-{b}/{SIZE}"
                    ):
                        raise ValueError(
                            (a, res.status_code, res.headers.get("Content-Range"))
                        )
                    with p.with_suffix(".part").open("wb") as f:
                        for chunk in res.iter_content(1024**2):
                            f.write(chunk)
                        if f.tell() != b - a + 1:
                            raise ValueError("short segment")
                p.with_suffix(".part").replace(p)
                print(a, flush=True)
                return
            except Exception as exc:
                if j == 3:
                    raise RuntimeError((a, str(type(exc)), str(exc)[:50])) from None
                time.sleep(1 + j)

    starts = list(range(0, SIZE, BLOCK))
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        list(pool.map(piece, starts))
    with ARCHIVE.with_suffix(".tmp").open("wb") as f:
        for a in starts:
            f.write((temp / str(a)).read_bytes())
    ARCHIVE.with_suffix(".tmp").replace(ARCHIVE)
    for a in starts:
        (temp / str(a)).unlink()


if __name__ == "__main__":
    download()
    with ARCHIVE.open("rb") as f:
        print(hashlib.file_digest(f, "sha256").hexdigest())

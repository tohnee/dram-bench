"""Hash-pin public bytes. Third party content remains in vault, never executed."""

from pathlib import Path

from v9.assets import check, fetch
from v11.core import read, require, sha

from v13.panel import D

V = Path("vault/v13")


def path(key):
    return Path("vault/v11/papers") / key if key.startswith("B") else V / key


def acquire():
    for name, item in read(D / "assets.json").items():
        f = path(name)
        if name == "nccl" and not f.exists():
            import requests

            r = requests.get(item["url"], timeout=45)
            r.raise_for_status()
            b = r.json()["body"].encode()
            require(sha(b) == item["sha256"] and len(b) == item["size"])
            f.parent.mkdir(exist_ok=True, parents=True)
            with f.open("xb") as h:
                h.write(b)
        if name != "nccl":
            fetch(f, item)
        check(f, item)


def source(key):
    f = path(key)
    check(f, read(D / "assets.json")[key])
    return f


if __name__ == "__main__":
    acquire()

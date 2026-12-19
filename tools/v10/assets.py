"""Pinned acquisition. Separate opt-in for the large official PHM 2018 train archive."""

import tarfile
import tempfile
from pathlib import Path

from v9.assets import check, fetch

from v10.core import D, V, digest, read, require


def tree(root):
    import hashlib

    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            h.update(
                p.relative_to(root).as_posix().encode() + b"\0" + digest(p).encode()
            )
    return h.hexdigest()


def acquire(download=False, phm=False):
    for row in read(D / "assets.json"):
        f = V / row["file"]
        if row["id"] == "B121" and not phm:
            continue
        if download:
            if row["id"] == "B121":
                from v10.phm_source import download as large

                large()
            else:
                fetch(f, row)
        check(f, row)
        if "tree" in row:
            dest = V / f.stem
            if download and not dest.exists():
                with tempfile.TemporaryDirectory(dir=V) as tmp, tarfile.open(f) as t:
                    t.extractall(tmp, filter="data")
                    (src,) = Path(tmp).iterdir()
                    require(
                        src.is_dir()
                        and not src.is_symlink()
                        and tree(src) == row["tree"]
                    )
                    src.rename(dest)
            require(tree(dest) == row["tree"])
        print(f.name, "OK", flush=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--phm", action="store_true")
    args = parser.parse_args()
    acquire(args.fetch, args.phm)

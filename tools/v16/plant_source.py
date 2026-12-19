"""Offline source provenance for the v16 plant audit. No downloads or cache replacement."""

import argparse
import contextlib
import gzip
import hashlib
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from v7 import external
from v9 import assets
from v10 import phm
from v11 import wafer_source
from v11.core import digest, encode, output, read, require, sha

PIN = Path("data/v16/plant-sources.json")


def files():
    sources = {
        "B118": ("vault/v9/wafer.tar.gz", read(assets.LOCK)["wafer.tar.gz"]["sha256"]),
        "B119": (str(external.V / external.ETCH), external.S[external.ETCH]["sha256"]),
        "B121": (str(phm.ARCHIVE), phm.LOCK),
        "X29": (str(wafer_source.V / "wm.zip"), wafer_source.LOCK),
    }
    return sources


def reductions(histories, maps):
    names = ["rows.json"] + [
        f"{i:02}_M0{j}.{suffix}"
        for i in range(1, 11)
        for j in (1, 2)
        for suffix in ("csv", "faults")
    ]
    with gzip.open(maps, "rb") as f:
        plain = hashlib.file_digest(f, "sha256").hexdigest()
    return {
        "B121": sha(encode([[name, digest(histories / name)] for name in names])),
        "X29": plain,
    }


def inventory(cold=False):
    sources = files()
    for p, lock in sources.values():
        require(digest(Path(p)) == lock)
    cached = reductions(phm.DIR, wafer_source.OUT)
    if cold:
        # Check the two expensive derived datasets against a new extraction, isolated from frozen v10/v11.
        with (
            tempfile.TemporaryDirectory() as where,
            contextlib.redirect_stdout(sys.stderr),
        ):
            scratch = Path(where)
            archive = wafer_source.V / "wm.zip"
            (scratch / "wm.zip").symlink_to(archive.resolve())
            histories = scratch / "histories"
            maps = scratch / "yield.csv.gz"
            with patch.object(phm, "V", scratch), patch.object(phm, "DIR", histories):
                phm.build()
            with (
                patch.object(wafer_source, "V", scratch),
                patch.object(wafer_source, "OUT", maps),
            ):
                wafer_source.build()
            require(reductions(histories, maps) == cached)
    return {
        "source_sha256": {k: v[1] for k, v in sources.items()},
        "derived_sha256": cached,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--cold",
        action="store_true",
        help="Rebuild and compare PHM and WM-811K outside existing caches",
    )
    output(inventory(cold=cli.parse_args().cold))

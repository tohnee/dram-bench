"""v18 local engineering checks. Never execute upstream build scripts or candidate Tcl."""

import sys
import tarfile
import tempfile
from pathlib import Path

from v11.core import output, read, require
from v17 import eda as upstream

from v18 import eda_axi, eda_sdc, eda_tb

RESULT = Path("results/v18/eda.json")


def extract(root):
    upstream.prepare()
    for name, sub, extensions in (
        ("PiyiHan.tgz", ("bench_crg/iwls_crg_m/",), (".v", ".sv", ".spec", ".sdc")),
        ("zanehpn.tgz", ("scripts/", "ecat/"), (".py",)),
    ):
        with tarfile.open(upstream.ARCHIVES / name) as f:
            members = [
                entry
                for entry in f
                if entry.isfile()
                and entry.name.split("/", 1)[1].startswith(sub)
                and entry.name.endswith(extensions)
            ]
            f.extractall(root, members=members, filter="data")


def native():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work).resolve()
        extract(root)
        tb = eda_tb.measure(root)
        sdc = eda_sdc.compact(eda_sdc.collect(root))
    result = {"B060": tb, "B061": sdc, "B006": eda_axi.native()}
    verify(result)
    return result


def verify(bundle=None):
    if bundle is None:
        bundle = read(RESULT)
    require(set(bundle) == {"B006", "B060", "B061"})
    return {
        "B006": eda_axi.verify(bundle["B006"]),
        "B060": eda_tb.verify(bundle["B060"]),
        "B061": eda_sdc.verify(bundle["B061"]),
        "official_end_to_end": 0,
        "rankable": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["verify"]:
        output(verify())
    elif sys.argv[1:] == ["native"]:
        output(native())
    else:
        raise SystemExit("Expected verify or native")

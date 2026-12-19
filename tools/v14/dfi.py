"""Reproduce public DFI #66 with fixed sources. Does not assert JESD270-4 compliance."""

import argparse
import importlib
import sys
import tempfile
from pathlib import Path

from v9.assets import check, fetch
from v11.core import output, read, require

from v14.inputs import D, V


def assets():
    for k, item in read(D / "dfi.json").items():
        fetch(V / k, item)


def replay():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "dfi66"
        root.mkdir()
        (root / "__init__.py").touch()
        for k, item in read(D / "dfi.json").items():
            path = V / k
            check(path, item)
            (
                root
                / ("dfi_signal_types.py" if k == "types.txt" else path.stem + ".py")
            ).write_bytes(path.read_bytes())
        sys.path.insert(0, tmp)
        try:
            before, after, h = [
                importlib.import_module("dfi66." + q)
                for q in ["before", "after", "pack"]
            ]
        finally:
            sys.path.remove(tmp)

    def membership(x):
        return {
            s.name: sorted(t.value for t in s.memory_types)
            if isinstance(s.memory_types, frozenset)
            else None
            for s in x.WCK_CONTROL_SIGNALS
        }

    old, new = membership(before), membership(after)
    require(old == dict.fromkeys(["wck_en", "wck_toggle", "wck_cs"]))
    for n in old:
        require(new[n] == ([] if n == "wck_cs" else ["hbm4"]) + ["lpddr5", "lpddr6"])
    probes = [0, (1 << 38) - 1] + [1 << j for j in range(38)]
    for raw in probes:
        pair = [
            (v % 1024, v // 1024 % 256, v // 262144)
            for v in [raw % 524288, raw // 524288]
        ]
        require(
            tuple(pair) == h.unpack_hbm4_cmdaddr(raw)
            and raw == h.pack_hbm4_cmdaddr(*pair)
        )
    bad = [(-1, 0, 0), (1024, 0, 0), (0, -1, 0), (0, 256, 0), (0, 0, 2), (0, 0, -1)]
    for a in bad:
        try:
            h.pack_hbm4_edge(*a)
        except ValueError:
            continue
        raise ValueError
    return {
        "before": old,
        "after": new,
        "packing_pairs": len(probes),
        "rejected": len(bad),
        "scope": "public DFI interface only",
        "die_events": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--assets", action="store_true")
    if p.parse_args().assets:
        assets()
    else:
        output(replay())

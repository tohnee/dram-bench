"""Prepare a private Verilator build configuration without changing upstream tasks.

An operator supplies the installed Darwin binary tree described in the handbook.
Never edit the system installation. Do not use a shared writable compiler cache.
"""

import argparse
import re
import shutil
from pathlib import Path

from .source import V, need


def stage(base, dest, private_tmp=False):
    base = base.resolve()
    need(base.is_dir() and not dest.exists())
    tool = Path("verilator-v5.038/share/verilator")
    template = tool / "include/verilated.mk"
    need((base / template).is_file() and (base / tool / "bin/verilator_bin").is_file())
    dest.mkdir(parents=True)
    for item in ("oss-cad-suite", "iverilog-v13", "bin", "openroad-runtime"):
        if (base / item).exists():
            (dest / item).symlink_to((base / item).resolve(), target_is_directory=True)
    shutil.copytree(base / tool, dest / tool)
    (dest / "verilator-v5.038/bin").symlink_to("share/verilator/bin")
    config = (dest / template).read_text()
    if private_tmp:
        config = "export TMPDIR := $(CURDIR)\n" + re.sub(
            "(?m)^OBJCACHE = .*", "OBJCACHE =", config
        )
    else:
        shim = dest / "local-cxx"
        shim.write_text('#!/bin/sh\nexport TMPDIR="$PWD"\nexec "$@"\n')
        shim.chmod(0o755)
        config = re.sub("(?m)^OBJCACHE = .*", "OBJCACHE = " + str(shim), config)
    (dest / template).write_text(config)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    args = parser.parse_args()
    stage(args.base, V / "isolated-tools")
    stage(args.base, V / "isolated-tools/private-tmp", True)

"""Offline entry point. No API or purchase path."""

import argparse
import os
from pathlib import Path

from v6.seal import private
from v11.core import output, read

from . import audit, compare, entry, evidence, field, native, panel, tasks


def main():
    p = argparse.ArgumentParser(prog="python -m v19")
    commands = p.add_subparsers(dest="op", required=True)
    for name in (
        "verify",
        "controls",
        "replay",
        "field",
        "archives",
        "program-control",
    ):
        c = commands.add_parser(name)
        if name == "archives":
            c.add_argument("--fetch", action="store_true")
    commands.add_parser("compare").add_argument("matrix", type=Path)
    for op in ("export", "grade"):
        c = commands.add_parser(op)
        c.add_argument("lane", choices=entry.LANES)
        c.add_argument("--split", choices=tasks.SPLITS, default="dev")
        if op == "grade":
            c.add_argument("answers", type=Path)
            c.add_argument("pin")
    c = commands.add_parser("freeze")
    c.add_argument("directory", type=private)
    c = commands.add_parser("sealed-grade")
    c.add_argument("directory", type=private)
    c.add_argument("pin")
    c.add_argument("program", type=private)
    c.add_argument("program_sha256")
    a = p.parse_args()
    if a.op == "compare":
        return compare.compare(read(a.matrix))
    if a.op == "export":
        return entry.packet(a.lane, a.split)
    if a.op == "grade":
        return entry.evaluate(
            a.lane, entry.parse(a.answers.read_bytes()), a.pin, a.split
        )
    if a.op == "freeze":
        return audit.freeze(a.directory)
    if a.op == "sealed-grade":
        return panel.sealed_grade(a.directory, a.pin, a.program, a.program_sha256)
    if a.op == "field":
        return field.status()
    if a.op == "controls":
        return audit.controls()
    if a.op == "verify":
        return evidence.verify()
    if a.op == "archives":
        evidence.same("archives", audit.archives(a.fetch))
        return {"exported": 14, "execution": None}
    if a.op == "program-control":
        evidence.same("reference", audit.reference())
        return {"verified": "QuickJS reference"}
    if a.op == "replay":
        evidence.same(
            "native", native.run([r for s in tasks.SPLITS for r in entry.material(s)])
        )
        return {"verified": "Ramulator, Icarus, OpenSTA, ngspice and theory"}


if __name__ == "__main__":
    os.umask(0o077)
    output(main())

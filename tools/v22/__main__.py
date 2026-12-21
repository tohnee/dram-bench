"""Local pairs, field status and opt-in external arithmetic are separate commands."""

import argparse
import json
from pathlib import Path

from v19 import field

from . import assessment, gdpx, report


def main():
    p = argparse.ArgumentParser(prog="python -m v22")
    sub = p.add_subparsers(dest="command", required=True)
    for action in ("layers", "verify", "controls", "field", "reference"):
        sub.add_parser(action)
    sub.add_parser(
        "gdpx", help="check a single local aggregate, never run GDPx"
    ).add_argument("record", type=Path)
    for action in ("export", "grade"):
        c = sub.add_parser(action)
        c.add_argument("layer", choices=assessment.LOCAL)
        if action == "export":
            c.add_argument("side", choices=("A", "B"))
        else:
            for key in ("form_a", "answer_a", "form_b", "answer_b"):
                c.add_argument(key, type=Path)
    args = p.parse_args()
    try:
        if args.command == "export":
            result = assessment.packet(args.layer, args.side)
        elif args.command == "grade":
            result = assessment.grade_forms(
                args.layer, [(args.form_a, args.answer_a), (args.form_b, args.answer_b)]
            )
        elif args.command == "gdpx":
            with args.record.open("rb") as f:
                result = gdpx.reconcile(f.read(65537))
        else:
            result = {
                "layers": report.build,
                "field": field.status,
                "verify": report.verify,
                "reference": gdpx.reference,
                "controls": report.controls,
            }[args.command]()
        print(
            json.dumps(
                result, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False
            )
        )
    except (ValueError, OSError, RecursionError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()

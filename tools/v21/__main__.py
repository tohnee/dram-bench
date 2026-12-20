"""No model runs or network requests from this command."""

import argparse
import json
from pathlib import Path

from . import audit


def main():
    parser = argparse.ArgumentParser()
    cmds = parser.add_subparsers(dest="action", required=True)
    cmds.add_parser("verify")
    cmds.add_parser("validate-sources")
    make = cmds.add_parser("publish")
    for name in ("home", "folder", "replay", "grades"):
        make.add_argument(name, type=Path)
    make.add_argument("--quota-snapshot", action="store_true")
    args = parser.parse_args()
    if args.action == "publish":
        report = audit.publish(
            args.home, args.folder, args.replay, args.grades, args.quota_snapshot
        )
    elif args.action == "verify":
        report = audit.check()
    else:
        report = audit.validate_sources()
    print(json.dumps(report, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()

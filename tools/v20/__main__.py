"""Public control runs are explicit. This CLI never contacts a model endpoint."""

import argparse
import json
from pathlib import Path

from v19 import entry, field, tasks

from . import boundary, native, runner
from . import source as s


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m v20")
    sub = p.add_subparsers(dest="op", required=True)
    for op in (
        "layers",
        "fetch",
        "audit",
        "verify",
        "field",
        "replay-dram",
        "replay-boundaries",
        "shortcuts",
    ):
        sub.add_parser(op)
    for op in ("export", "grade"):
        c = sub.add_parser(op)
        c.add_argument("lane", choices=(*entry.LANES, "timing", "first"))
        c.add_argument("--split", choices=tasks.SPLITS, default="dev")
        if op == "grade":
            c.add_argument("answers", type=Path)
            c.add_argument("pin")
    for op in ("export-public", "grade-public", "prepare-native"):
        c = sub.add_parser(op)
        c.add_argument("key")
        if op != "export-public":
            c.add_argument("answer", type=Path)
        if op != "grade-public":
            c.add_argument("destination", type=Path)
    c = sub.add_parser("controls")
    c.add_argument(
        "group",
        choices=(
            "silicon",
            "parser",
            "chipbench",
            "rtllm",
            "code",
            "qa",
            "heavy",
            "compat",
            "gitlinks",
            "isolation",
            "timeouts",
        ),
    )
    c.add_argument("destination", type=Path)
    c.add_argument("--jobs", type=int, default=2)
    a = p.parse_args(argv)
    if a.op == "layers":
        return runner.suite()
    if a.op == "field":
        return field.status()
    if a.op == "verify":
        from . import audit

        return audit.verify()
    if a.op == "shortcuts":
        return boundary.shortcut()
    if a.op == "replay-dram":
        return native.drams()
    if a.op == "replay-boundaries":
        s.need(boundary.replay() == s.load(s.DATA / "boundaries.json"), "net drift")
        return {"matched": 100, "official": False}
    if a.op in ("export", "grade"):
        if a.lane in ("first", "timing"):
            s.need(a.split == "dev", "local public dev split only")
        if a.lane == "first":
            return (
                boundary.packet()
                if a.op == "export"
                else boundary.grade(s.load(a.answers), a.pin)
            )
        return runner.dispatch(
            a.op, a.lane, a.split, getattr(a, "answers", None), getattr(a, "pin", None)
        )
    if a.op == "fetch":
        s.fetch()
    items = runner.frozen()
    if a.op in ("fetch", "audit"):
        return {
            "locked": len(items),
            "public": 1264,
            "extension_only": 355,
            "model_score": None,
        }
    if a.op == "controls":
        s.need(0 < a.jobs <= 16)
        target = a.destination
        target.parent.mkdir(exist_ok=True, parents=True)
        s.need(not target.exists(), "new output path required")
        if a.group == "parser":
            return runner.validation(target)
        if a.group == "silicon":
            runner.si_control(target, a.jobs)
        elif a.group == "isolation":
            from .isolation import compare_sandbox

            compare_sandbox(target, a.jobs)
        elif a.group == "timeouts":
            from .compat import timeout_controls

            timeout_controls(target)
        elif a.group == "gitlinks":
            from .compat import gitlink_controls

            gitlink_controls(target)
        elif a.group == "compat":
            from .compat import controls

            controls(target)
        else:
            native.controls([a.group], target, a.jobs)
        return {"control": a.group, "output": str(target), "model_score": None}
    card = items[a.key]
    if a.op == "export-public":
        s.export(card, a.destination)
        return {"id": a.key, "input": s.seal(s.public(card))}
    answer = s.load(a.answer)
    if a.op == "prepare-native":
        return runner.stage_native(card, answer, a.destination)
    return dict(
        id=a.key,
        input=s.seal(s.public(card)),
        answer=s.seal(answer),
        **runner.grade(card, answer),
    )


if __name__ == "__main__":
    print(
        json.dumps(
            main(), indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True
        )
    )

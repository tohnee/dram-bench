"""DRAM Bench 0.3 entrypoint. No API calls; inputs and verifier are separate."""

import argparse, json, tempfile
from pathlib import Path
import os

if Path("vault/v3/tools/usr/bin/iverilog").is_file():
    os.environ.setdefault("BENCH_EDA", str(Path("vault/v3/tools/usr").resolve()))
from v3 import engine as e, native, sources, bridge, dpb


def emit(obj, target=None):
    if target is None:
        print(json.dumps(obj, ensure_ascii=False, indent=1, allow_nan=False))
        return
    if Path(target).exists():
        raise FileExistsError(target)
    e.save(target, obj)


def external(args):
    if args.suite == "siliconbench":
        return native.si_results(e.read(args.source))
    if args.suite == "semiconductor_agent":
        return native.mi_results(e.read(args.source))
    files = sorted(Path(args.source).rglob("report.json"))
    if not files:
        raise ValueError("No report.json found")
    return native.ic_results([e.read(p) for p in files], args.suite == "iclayout_core")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ["fetch", "check"]:
        a = sub.add_parser(cmd)
        a.add_argument(
            "scope",
            choices=["trial", "catalog", "all", "runtime"],
            default="trial",
            nargs="?",
        )
    sub.add_parser("audit")
    sub.add_parser("replay")
    sub.add_parser("inspect-upstreams")
    sub.add_parser("ic-smoke")
    a = sub.add_parser("export")
    a.add_argument("task")
    a.add_argument("dest")
    a = sub.add_parser("feedback")
    a.add_argument("task", choices=["rtl-probe", "dv-probe", "rtl", "dv", "timing"])
    a.add_argument("file")
    a = sub.add_parser("grade")
    a.add_argument("answers")
    a.add_argument("--model", required=True)
    a.add_argument("--effort", required=True)
    a.add_argument("--out", required=True)
    a = sub.add_parser("dpb")
    a.add_argument("dest")
    a.add_argument("--root", default=dpb.VENDOR)
    a = sub.add_parser("evalforge")
    a.add_argument("db")
    a.add_argument("--backend")
    a.add_argument("--extra", action="append", default=[])
    a.add_argument("--private", action="append", default=[])
    a.add_argument("--cards", action="append", default=[])
    a.add_argument("--only", action="store_true")
    a = sub.add_parser("normalize")
    a.add_argument(
        "suite",
        choices=["iclayout", "iclayout_core", "siliconbench", "semiconductor_agent"],
    )
    a.add_argument("source")
    a.add_argument("--out", required=True)
    a = sub.add_parser("card")
    a.add_argument("normalized")
    a.add_argument("--model", required=True)
    a.add_argument("--protocol", required=True)
    a.add_argument("--out", required=True)
    args = p.parse_args()
    cmd = args.cmd
    if cmd in ("check", "fetch"):
        emit(sources.prepare(args.scope, cmd == "fetch"))
    elif cmd == "audit":
        fixed = e.validate()
        with tempfile.TemporaryDirectory() as d:
            data = dpb.integrate(Path(d) / "overlay")
        for f, h in e.read(e.ART / "checksums.json").items():
            if e.sha(f) != h:
                raise ValueError(f)
        emit(
            dict(
                suites=fixed["suites"],
                dpb=data,
                import_cards=len(list(bridge.origin_cards())),
            )
        )
    elif cmd == "replay":
        sources.prepare("trial")
        report = e.published()
        if report != e.validate():
            raise ValueError("replay differs from published evidence")
        emit(report["suites"])
    elif cmd == "inspect-upstreams":
        sources.prepare("all")
        index = sources.native_index()
        if index != e.read(e.INPUT / "index.json"):
            raise ValueError("upstream drift")
        emit({k: len(rows) for k, rows in index.items()})
    elif cmd == "ic-smoke":
        emit(native.ic_smoke())
    elif cmd == "export":
        e.deliver(args.task, args.dest)
    elif cmd == "feedback":
        emit(e.feedback(args.task, args.file))
    elif cmd == "grade":
        sources.prepare("trial")
        emit(e.build(Path(args.answers), args.model, args.effort), args.out)
    elif cmd == "dpb":
        emit(dpb.integrate(args.dest, args.root))
    elif cmd == "evalforge":
        values = [] if args.only else list(bridge.origin_cards())
        for path in args.extra:
            values.extend(bridge.engineering(e.read(path)))
        for path in args.private:
            values.append(bridge.sealed(path))
        for path in args.cards:
            values.append(bridge.card(**e.read(path)))
        report = bridge.evalforge(args.db, values, args.backend)
        if (
            not args.only
            and not (args.extra or args.private or args.cards or args.backend)
            and report != e.read(e.ART / "evalforge.json")
        ):
            raise RuntimeError("EvalForge parity failed")
        emit(report)
    elif cmd == "normalize":
        emit(external(args), args.out)
    elif cmd == "card":
        emit(
            bridge.imported(e.read(args.normalized), args.model, args.protocol),
            args.out,
        )


if __name__ == "__main__":
    main()

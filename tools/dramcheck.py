"""DRAM Bench v0.4. Scoring development diagnostics cannot confer production authority."""

import os, argparse, json, hashlib
from pathlib import Path
from v4 import panel as p, latency, charge, transfer, history, quant

ROOT = Path("results/v4")
LOCK = "bf66fa641db8d1b75bab20a2c0e546c3abdcce56cc44f00d0b7d8787fb5b2e5c"
LABEL = "GPT-6.3 Astra Max / Python"


def published():
    return p.grade(ROOT / "answers", LABEL, LOCK, True)


def quantitative_replay():
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        public = dest / "public"
        public.mkdir()
        salt = bytes.fromhex(p.read(ROOT / "sessions.json")["retired_quant_nonce"])
        (dest / "private.key").write_bytes(salt)
        for name, data in quant.dispatch(quant.cases(), salt)[1].items():
            (public / name).write_bytes(data)
        return quant.grade(dest, ROOT / "numeric.jsonl")


def audit():
    for k, h in p.read(ROOT / "checksums.json").items():
        p.check(hashlib.sha256(Path(k).read_bytes()).hexdigest() == h, "changed " + k)
    score = published()
    for name, result in [
        ("controls", p.controls()),
        ("history", history.audit()),
        ("quant", quant.audit()),
        ("numeric", quantitative_replay()),
        ("max", score),
        ("transfer", transfer.evaluate(ROOT / "forecast", True)),
    ]:
        p.check(
            p.encode(result) == p.encode(p.read(ROOT / (name + ".json"))),
            "different outcome " + name,
        )
    return dict(
        protocol=p.VERSION,
        files_verified=True,
        summary=score["summary"],
        vendor_holdout=p.read(ROOT / "transfer.json")["macro"],
        production_authorized=False,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    for name in ("audit", "verify-data", "spice", "controls"):
        cmd.add_parser(name)
    for name in ("export", "dpb", "evalforge", "transfer-export"):
        sub = cmd.add_parser(name)
        sub.add_argument("dest")
        if name == "dpb":
            sub.add_argument("--root")
        if name == "export":
            sub.add_argument("--seed", type=int, default=p.SEED)
        if name == "evalforge":
            sub.add_argument(
                "--run", nargs=2, metavar=("FOLDER", "MODEL"), action="append"
            )
            sub.add_argument("--lock")
    for name in ("grade", "transfer-grade"):
        sub = cmd.add_parser(name)
        sub.add_argument("folder")
        sub.add_argument("--model", required=True)
        if name == "grade":
            sub.add_argument("--lock", required=True)
        sub.add_argument("--out", required=True)
    args = parser.parse_args()
    c = args.command
    if c == "audit":
        res = audit()
    elif c == "verify-data":
        res = latency.verify()
        p.check(
            res == p.read(ROOT / "latency.json")
            and transfer.extract() == p.read(transfer.DATA),
            "raw measurement drift",
        )
    elif c == "spice":
        os.environ.setdefault("BENCH_EDA", str(Path("vault/v3/tools/usr").resolve()))
        res = charge.verify()
        for a, b in zip(
            res["traces"], p.read(ROOT / "spice.json")["traces"], strict=True
        ):
            p.check(
                a["cluster"] == b["cluster"]
                and a["deck_sha256"] == b["deck_sha256"]
                and a["volts"].keys() == b["volts"].keys()
                and max(abs(x - b["volts"][k]) for k, x in a["volts"].items()) <= 1e-5,
                "changed spice measurement",
            )
        res.pop("traces")
    elif c == "controls":
        res = p.controls()
    elif c == "export":
        res = p.export(args.dest, args.seed)
    elif c == "grade":
        res = p.grade(args.folder, args.model, args.lock)
        p.save(args.out, res)
        res = res["summary"]
    elif c == "transfer-export":
        res = transfer.export(args.dest)
    elif c == "transfer-grade":
        res = transfer.evaluate(args.folder)
        p.save(args.out, dict(res, model=args.model))
        res = res["macro"]
    elif c == "dpb":
        res = p.overlay(args.dest, args.root)
    elif c == "evalforge":
        if args.run:
            p.check(args.lock, "supply the shared pre-run lock")
            reports = [p.grade(folder, model, args.lock) for folder, model in args.run]
        else:
            p.check(not args.lock, "--lock requires --run")
            reports = [published()]
        res = p.evalforge(args.dest, reports)
    print(json.dumps(res, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()

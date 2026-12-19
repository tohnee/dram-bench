"""Optional, local-only sibling inputs. No independent mechanism or enterprise validation implied."""

from pathlib import Path
import argparse, os, secrets
from v6.seal import require, read, encode, sha
from v9.stress import cases, execute, exact, grade, outcome, PROMPT
from v9.pilot import dump


def summary(packet):
    return dict(
        n=24,
        families=1,
        source="four-bank synthetic repair",
        status_at_creation="unissued",
        prompt=sha(PROMPT.encode()),
        packet_sha256=sha(encode(packet)),
    )


def create(dest):
    require(
        not dest.resolve().is_relative_to(Path.cwd().resolve()) and not dest.exists()
    )
    data = list(cases(secrets.randbits(192)))
    public = {sha(encode(x)) for x in cases()}
    unseen = {sha(encode(x)) for x in data}
    require(len(unseen) == 24 and not (unseen & public))
    packet = dict(inputs=data, optimal=[exact(x) for x in data])
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(encode(packet))
    return summary(packet)


def check(packet, receipt):
    require(
        receipt == summary(packet)
        and len(packet["inputs"]) == len(packet["optimal"]) == 24
    )
    for x, w in zip(packet["inputs"], packet["optimal"]):
        require(
            outcome(x, w["witness"]) == w["best"] and outcome(x, x["start"]) is not None
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="action", required=True)
    for k in ("create", "check", "grade"):
        p = sub.add_parser(k)
        p.add_argument("packet", type=Path)
        if k != "create":
            p.add_argument("receipt", type=Path)
        if k == "grade":
            p.add_argument("submission", type=Path)
    arg = ap.parse_args()
    if arg.action == "create":
        print(dump(create(arg.packet)), end="")
    else:
        packet = read(arg.packet)
        check(packet, read(arg.receipt))
        if arg.action == "check":
            print("v9 holdout matches receipt")
        else:
            a = packet["inputs"]
            plans = execute(a, arg.submission.read_text())
            print(dump(grade(a, [v["best"] for v in packet["optimal"]], plans)))

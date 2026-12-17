"""Public, feedback-limited SV practice. Hold back transformed vectors until pass."""

from .ddr import R, cases, simulate, digest
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib, json, sys
import random


def variants(seed):
    rng = random.Random(seed)
    rows = cases()
    for x in rows:
        shift = rng.randrange(10, 800)
        bg = rng.randrange(4)
        bank = rng.randrange(4)
        x["prefix"] = [[t + shift, c, g ^ bg, b ^ bank] for t, c, g, b in x["prefix"]]
        c, g, b = x["query"]
        x["query"] = [c, g ^ bg, b ^ bank]
        x["ticks"] = [t + shift for t in x["ticks"]]
    rng.shuffle(rows)
    return rows


def grade(source, seed):
    rows = cases()
    try:
        result = simulate(rows, source=source)
        for x, actual in zip(rows, result):
            if x["expected"] != actual:
                return dict(
                    passed=False, first=x["id"], got=actual, expected=x["expected"]
                )
        tests = variants(seed)
        rerun = simulate(tests, source=source)
        return dict(
            passed=all(x["expected"] == a for x, a in zip(tests, rerun)),
            phase="metamorphic",
        )
    except ValueError:
        return dict(passed=False, phase="invalid output or build failed")


def start(target):
    target.mkdir()
    src = Path(__file__).with_name("history.sv").read_text()
    # Three distinct bugs: wrong comparison, lost address scope, stale time origin.
    broken = (
        src.replace("dt<lim(0,", "dt<=lim(0,")
        .replace("g[j]==grp ? lim(7", "g[j]!=grp ? lim(7")
        .replace("now_ck-first_act", "now_ck")
    )
    (target / "history.sv").write_text(broken)
    (target / "contract.json").write_text(json.dumps(cases(), indent=1))


def submit(candidate, log, seed):
    history = json.loads(log.read_text()) if log.exists() else []
    if len(history) >= 6 or (history and history[-1]["result"]["passed"]):
        raise ValueError("closed")
    item = dict(
        previous=digest(history),
        sha=hashlib.sha256(candidate.read_bytes()).hexdigest(),
        result=grade(candidate, seed),
    )
    history.append(item)
    log.write_text(json.dumps(history, indent=2))
    return item["result"]


def smoke():
    with TemporaryDirectory() as t:
        p = Path(t) / "session"
        start(p)
        f = p / "history.sv"
        log = p / "rounds.json"
        fixes = {
            "tRCD_RD": ("dt<=lim(0,", "dt<lim(0,"),
            "tCCD_L": ("g[j]!=grp ? lim(7", "g[j]==grp ? lim(7"),
            "tCCD_S": ("g[j]!=grp ? lim(7", "g[j]==grp ? lim(7"),
            "metamorphic": ("now_ck<lim(10", "now_ck-first_act<lim(10"),
        }
        while True:
            r = submit(f, log, 617)
            if r["passed"]:
                break
            k = r.get("phase", r.get("first", "").split("-", 2)[-1])
            f.write_text(f.read_text().replace(*fixes[k]))
        return json.loads(log.read_text())


if __name__ == "__main__":
    if len(sys.argv) == 1:
        (R / "debug.json").write_text(json.dumps(smoke(), indent=2) + "\n")
    elif sys.argv[1] == "start":
        start(Path(sys.argv[2]))
    else:
        print(submit(Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])))

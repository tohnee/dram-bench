"""Read-only replay of the pinned DRAMpyML release. No model or JEDEC score."""

import argparse
import hashlib
import importlib
import json
import re
import sys
import tarfile
import tempfile
from collections import Counter
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "data/v5/dram-lock.json"
REPORT = ROOT / "results/v5/dram-native.json"


MODIFIED = {
    "ddr3_8banks": {"nbrOfBanks": 8},
    "ddr4_4banks": {"nbrOfBanks": 4},
    "hbm2_4banks": {"nbrOfBanks": 4},
}


def plan(profiles):
    """Manual probes. One record is a correlated trace, never a test question."""
    items = []

    def row(rule, prefix, query, ticks, expected, category):
        items.append(
            {
                "id": name + "/" + rule,
                "prefix": prefix,
                "query": query,
                "ticks": ticks,
                "expected": expected,
                "category": category,
            }
        )

    def edge(rule, prefix, query, t, category="window"):
        # Include an immediate check to expose missing constraints. Deduplicate
        # e.g. if t-1 is already the first tick after issuing the prefix.
        ticks = sorted({prefix[-1][0] + 1, t - 1, t, t + 1})
        if ticks[0] <= prefix[-1][0]:
            raise ValueError(rule)
        row(rule, prefix, query, ticks, [i >= t for i in ticks], category)

    act = [[0, "ACT"]]
    for name, p in profiles.items():
        row("closed-read", [], "RD", [0, 100], [False, False], "state")
        row("double-act", act, "ACT", [1, 1024], [False, False], "state")
        row("refresh-open", act, p["refresh"], [1024], [False], "state")
        edge("activate-read", act, "RD", p["act_rd"])
        edge("activate-write", act, "WR", p["act_wr"])
        edge("activate-precharge", act, p["pre"], p["act_pre"])
        edge("all-precharge", act, p["pre_all"], p["act_pre"], "consistency")
        edge("refresh-recovery", [[0, p["refresh"]]], "ACT", p["refresh_act"])
        if p["self_refresh"]:
            enter, leave, interval = p["self_refresh"]
            edge("self-refresh-dwell", [[0, enter]], leave, interval, "consistency")
    name = "ddr3"
    for rule, start, query, interval in [
        ("read-spacing", "RD", "RD", 4),
        ("read-write", "RD", "WR", 8),
        ("write-read", "WR", "RD", 18),
        ("read-precharge", "RD", "PRE", 6),
        ("write-precharge", "WR", "PRE", 24),
        ("auto-read-reopen", "RDA", "ACT", 16),
        ("auto-write-reopen", "WRA", "ACT", 34),
        ("precharge-reopen", "PRE", "ACT", 10),
    ]:
        edge(rule, act + [[32, start]], query, 32 + interval)
    edge("rank-activate", act, "ACT/b1", 5)
    edge("power-down", [[0, "PDE"]], "PDX", 3)
    edge("power-up", [[0, "PDE"], [5, "PDX"]], "ACT", 11)
    edge("exit-self-refresh", [[0, "SRE"], [10, "SRX"]], "ACT", 106)
    edge("dll-after-exit", [[0, "SRE"], [10, "SRX"], [106, "ACT"]], "RD", 522)
    edge("refresh-spacing", [[0, "REF"]], "REF", 88)
    name = "ddr4"
    edge("other-group-activate", act, "ACT/g1", 4, "consistency")
    for name, k, target, gap in [
        ("ddr4_4banks", "same", "/b1", 5),
        ("ddr4", "other", "/g1", 4),
    ]:
        edge(
            k + "-group-read",
            act + [[8, "ACT" + target], [32, "RD"]],
            "RD" + target,
            32 + gap,
            "modified" if name in MODIFIED else "window",
        )
    name = "ddr4"
    # Observability only: a single interval is not a hard per-refresh deadline.
    row(
        "long-idle",
        [[0, "REF"]],
        "ACT",
        [3644, 16 * 3644, 1024 * 3644],
        None,
        "observation",
    )
    name = "hbm2"
    edge("other-group-activate", act, "ACT/g1", 3)
    row("other-pseudochannel", act, "ACT/p1", [1, 2, 3, 4], None, "observation")
    # Stock DDR4 and HBM2 each have a single bank in a group.
    name = "hbm2_4banks"
    edge("same-group-activate", act, "ACT/b1", 4, "modified")
    name = "ddr4_4banks"
    edge("same-group-activate", act, "ACT/b1", 5, "modified")
    # Separate tRRD and tFAW to avoid a vacuous window check.
    name = "ddr3_8banks"
    edge(
        "fifth-activate",
        [[0, "ACT"], [6, "ACT/b1"], [11, "ACT/b2"], [16, "ACT/b3"]],
        "ACT/b4",
        24,
        "modified",
    )
    edge(
        "sliding-window",
        [[0, "ACT"], [6, "ACT/b1"], [11, "ACT/b2"], [16, "ACT/b3"], [24, "ACT/b4"]],
        "ACT/b5",
        30,
        "modified",
    )
    return items


def transitions(net, label):
    op, *suffix = label.split("/")
    select = {"b": "bank", "g": "bank_group", "p": "pseudochannel", "r": "rank"}
    coords = {select[k[0]]: int(k[1:]) for k in suffix}
    keys = []
    for (coord, command), indexes in net.transitions.items():
        if str(command) != op:
            continue
        fields = vars(coord)
        if any(fields.get(key) != value for key, value in coords.items()):
            continue
        if all(v is None or v == coords.get(k, 0) for k, v in fields.items()):
            keys.append(indexes)
    if len(keys) != 1:
        raise ValueError(f"ambiguous or absent coordinate: {label}")
    return keys[0]


def issue(net, label, t):
    net.current_time = t
    net.evaluate()
    candidates = [i for i in transitions(net, label) if net.can_fire_transition(i)]
    if len(candidates) != 1 or not net.fire_transition(candidates[0]):
        raise RuntimeError(f"unexpected prefix or firing failure {label} at {t}")


def worker():
    """Runs only in the box, using its read-only pinned source tree."""
    if Path.cwd() != Path("/work") or Path(__file__) != Path("/audit/v5/probe.py"):
        raise RuntimeError("Only run the upstream worker via the isolated launcher")
    sys.path.insert(0, "/dbdeps")
    profiles = json.load(sys.stdin)
    observations = {}
    last = None
    prototypes = {}
    for x in plan(profiles):
        name = x["id"].split("/")[0]
        variant = name in MODIFIED
        mod = name.split("_")[0] if variant else name
        key = (name, x["prefix"])
        if last != key:
            module = importlib.import_module("drampyml.memspecs." + mod.split("_")[0])
            spec = dict(getattr(module, profiles[mod]["spec"]))
            if variant:
                spec.update(MODIFIED[name])
            factory = importlib.import_module(
                "drampyml.standards." + mod
            ).create_standard
            if name not in prototypes:
                prototypes[name] = factory(spec).petri_net
            net = deepcopy(prototypes[name])
            for t, label in x["prefix"]:
                issue(net, label, t)
            last = key
        ids = transitions(net, x["query"])
        got = []
        for t in x["ticks"]:
            net.current_time = t
            got.append(any(net.can_fire_transition(i) for i in ids))
        # Confirm each first counterexample by actually firing a fresh net.
        if x["expected"] is not None and got != x["expected"]:
            t = next(t for t, v, w in zip(x["ticks"], got, x["expected"]) if v != w)
            replay = factory(dict(spec)).petri_net
            for u, label in x["prefix"]:
                issue(replay, label, u)
            if got[x["ticks"].index(t)]:
                issue(replay, x["query"], t)
            else:
                replay.current_time = t
                replay.evaluate()
                if any(
                    replay.fire_transition(i) for i in transitions(replay, x["query"])
                ):
                    raise RuntimeError("query and firing disagree")
        observations[x["id"]] = got
    print(json.dumps(observations))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_archive(lock):
    archive = lock["archive"]
    declared = next(
        e
        for e in json.loads((ROOT / "data/extensions.json").read_text())
        if e["path"] == "vendor/DRAMBench.tar.gz"
    )
    if archive != declared or lock["head_commit"] != archive["revision"]:
        raise ValueError("revision or release manifest mismatch")
    path = ROOT / archive["path"]
    if path.stat().st_size != archive["size"] or digest(path) != archive["sha256"]:
        raise ValueError("DRAMBench archive mismatch")
    return path


def replay(lock):
    sys.path.insert(0, str(ROOT / "tools"))
    import box

    path = check_archive(lock)
    with tempfile.TemporaryDirectory() as d:
        with tarfile.open(path) as tar:
            if tar.pax_headers.get("comment") != lock["head_commit"]:
                raise ValueError("archive revision mismatch")
            tar.extractall(d, filter="data")
        tree = next(Path(d).glob("*/drampyml")).parent

        def run(args, stdin=""):
            result = box.run(
                ["/usr/bin/python3", *args],
                tree,
                stdin,
                timeout=150,
                mounts=[
                    (ROOT / "vault/v3/dbdeps", "/dbdeps"),
                    (__file__, "/audit/v5/probe.py"),
                ],
            )
            if result.returncode:
                raise RuntimeError((result.stdout + result.stderr)[-1300:])
            return result.stdout

        log = run(
            [
                "-c",
                "import sys;sys.path.insert(0,'/dbdeps');import pytest;sys.exit(pytest.main(['-q','-p','no:cacheprovider','tests/test_create_standards.py']))",
            ]
        )
        if not re.search(r"\b10 passed\b", log):
            raise RuntimeError(log[-500:])
        return json.loads(
            run(["/audit/v5/probe.py", "_worker"], json.dumps(lock["profiles"]))
        )


def report(lock, observations):
    rows = plan(lock["profiles"])
    if len(rows) != len(observations) or {r["id"] for r in rows} != observations.keys():
        raise ValueError("missing, extra or duplicate probes")
    totals = Counter()
    disagreements = []
    for x in rows:
        got = observations[x["id"]]
        if (
            not isinstance(got, list)
            or len(got) != len(x["ticks"])
            or any(type(v) is not bool for v in got)
        ):
            raise ValueError("invalid result shape")
        x["observed"] = got
        if x["expected"] is None:
            totals["observation_only_ticks"] += len(got)
            continue
        totals["compared_ticks"] += len(got)
        for expected, actual in zip(x["expected"], got):
            totals[
                ("accept" if actual else "reject")
                + ("_expected" if actual == expected else "_unexpected")
            ] += 1
        if x["expected"] != got:
            disagreements.append(x["id"])
    return {
        "schema": lock["schema"],
        "revision": lock["head_commit"],
        "driver_sha256": digest(Path(__file__)),
        "lock_sha256": digest(LOCK),
        "deps_sha256": digest(ROOT / lock["deps"]),
        "official_nonempty_net_tests_passed": 10,
        "public_families": len({p["spec"] for p in lock["profiles"].values()}),
        "stock_builders": len(lock["profiles"]),
        "modified_topologies": MODIFIED,
        "diagnostic_groups": len(rows),
        "stock_groups": sum(x["id"].split("/")[0] in lock["profiles"] for x in rows),
        "counts": dict(totals),
        "disagreements": disagreements,
        "eligible_for_model_scoring": False,
        "jedec_coverage": None,
        "rows": rows,
    }


def verify(lock, saved):
    check_archive(lock)
    rebuilt = report(lock, {x["id"]: x["observed"] for x in saved["rows"]})
    if json.dumps(rebuilt, sort_keys=True) != json.dumps(saved, sort_keys=True):
        raise ValueError("inconsistent report, lock or driver")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument(
        "--write", action="store_true", help="Regenerate after native replay"
    )
    args.add_argument(
        "--check",
        action="store_true",
        help="Verify saved evidence without executing the upstream model",
    )
    options = parser.parse_args()
    lock = json.loads(LOCK.read_text())
    if options.check:
        data = json.loads(REPORT.read_text())
        verify(lock, data)
    else:
        data = report(lock, replay(lock))
        if options.write:
            REPORT.parent.mkdir(exist_ok=True, parents=True)
            meta = {k: v for k, v in data.items() if k != "rows"}
            lines = ",\n".join(
                "    " + json.dumps(r, separators=(",", ":")) for r in data["rows"]
            )
            REPORT.write_text(
                json.dumps(meta, indent=2)[:-2]
                + ',\n  "rows": [\n'
                + lines
                + "\n  ]\n}\n"
            )
        elif data != json.loads(REPORT.read_text()):
            raise ValueError("native replay differs from stored evidence")
    print(json.dumps({k: v for k, v in data.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["_worker"]:
        worker()
    else:
        main()

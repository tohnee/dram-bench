"""Public-only audit: no network, private keys, candidate execution or model calls."""

import csv
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

from v6.seal import valid
from v11.core import bounded, digest, output, read, require

from v16 import active, devices, engineering, field, host, plant, stimuli
from v16.trial16 import ABSENT, MODELS, ORDER, TASKS, D, R, check

MANIFEST = R / "manifest.json"
TOP = {"X05", "X07", "X23", "X46", "X47", "X50", "X55", "B118", "B119", "B121", "X29"}


def registry():
    with (D / "review.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    require(
        [r["id"] for r in rows]
        == [f"B{i:03}" for i in range(1, 130)] + [f"X{i:02}" for i in range(1, 63)]
    )
    require(
        all(
            r["note16"]
            and r["group16"]
            and (not r["evidence16"] or Path(r["evidence16"]).is_file())
            for r in rows
        )
    )
    require(
        {r["id"] for r in rows if r["role16"] == "优先重验" and r["evidence16"]} == TOP
    )
    return dict(Counter(r["role16"] for r in rows))


def compatible(s, n, b):
    require(s["n"] == n and s["positive"] == b and 0 <= b <= n)
    e, r, h = s["miss"], s["release"], s["false_hold"]
    require(all(type(u) is int for u in [e, r, h, n, b]))
    require(0 <= e <= min(r, b) and 0 <= h == n - b - r + e)
    require(s["coverage"] == r / n and s["net"] == (r - 9 * e) / n)
    require(
        s["residual"] == (e / r if r else None)
        and s["miss_rate"] == (e / b if b else None)
    )
    lo = (64 * e + h) / (81 * n)
    hi = (81 * (e + h) + 64 * (b - e) + r - e) / (81 * n)
    require(bounded(s["brier"], 0, 1) and lo - 1e-12 <= s["brier"] <= hi + 1e-12)


def nested(a, size, events):
    """Bad and good counts of nested score prefixes cannot decrease."""
    n, b = a["n"], a["positive"]
    r, e = a["release"], a["miss"]
    require(0 <= size <= n and max(0, size - n + b) <= events <= min(b, size))
    if size < r:
        require(0 <= e - events <= r - size)
    else:
        require(0 <= events - e <= size - r)


def validate_ticket(score):
    for key, n, b in [("disjoint_v6", 300, 1), ("overlap_sensitivity", 561, 8)]:
        a = score[key]
        compatible(a, n, b)
        k = n // 20
        require(a["review"] == k and bounded(a["hits"], 0, b))
        require(
            a["recall"] == a["hits"] / b
            and a["precision"] == a["hits"] / k
            and bounded(a["AP"], 1 / n, 1)
        )

        nested(a, n - k, b - a["hits"])
        if b == 1:
            # A sole positive contributes exactly the reciprocal of the
            # last rank in its score group. At capacity it must be found.
            end = round(1 / a["AP"])
            require(1 <= end <= n and a["AP"] == 1 / end)
            if end <= k:
                require(a["hits"] == 1)
            else:
                require(a["hits"] <= k / end)


def validate_row(score):
    modules = score["modules"]
    require(len(modules) == 7)
    for b in modules:
        compatible(b, 2048, 512)
        require(bounded(b["weak_half"], 0, 0.5))
        nested(b, 1024, b["weak_half"] * 1024)
    require(
        mean(b["weak_half"] for b in modules) == score["module_macro"]
        and score["worst"] == max(b["weak_half"] for b in modules)
    )


def collect(pilot, obs):
    pin = check()
    require(
        pilot["plan"] == pin
        and pilot["rankable"] is pilot["cross_vendor"] is False
        and pilot["extra_spend_authorized"] == 0
    )
    x = host.replay(obs)
    require(x == pilot["host"])
    records = pilot["records"]
    require(set(records) == {f"{j}-{m}" for j, m in ORDER})
    controls = pilot["controls"]
    require(controls["event_count"]["disjoint_v6"]["positive"] == 1)
    validate_ticket(controls["prior"])
    require(abs(controls["midrank"]["module_macro"] - 0.04974330) < 1e-7)
    receipts = set()
    passed = set()
    attempts = tokens = 0
    by = {m: {t: [] for t in TASKS} for m in MODELS}
    for j, m in ORDER:
        k = f"{j}-{m}"
        r = records[k]
        require(
            r["status"]
            in {
                "ok",
                "timeout",
                "invalid_session",
                "over_budget",
                "missing",
                "incomplete",
            }
        )
        if r["status"] in ("missing", "incomplete"):
            require(set(r) == {"status"})
            continue
        attempts += 1
        request = r["request"]
        require(
            request["model"] == m and request["round"] == j and request["plan"] == pin
        )
        require(
            request["ordinary"] is request["below80"] is True
            and request["credits"] is False
        )
        require(0 < request["start"] < obs["decisions"]["issued"])
        require(valid(r["receipt"]) and r["receipt"] not in receipts)
        receipts.add(r["receipt"])
        keys = {"request", "receipt", "seconds", "status", "tokens"}
        if r["status"] != "ok":
            require(set(r) == keys)
            continue
        passed.add(k)
        require(set(r) == keys | {"source", "scores", "commitments"})
        require(
            valid(r["source"])
            and 0 < r["seconds"] <= 240
            and type(r["tokens"]) is int
            and 0 < r["tokens"] <= 64000
        )
        tokens += r["tokens"]
        scores = r["scores"]
        require(set(scores) == set(TASKS) == set(r["commitments"]))
        require(scores["traffic"] == x["methods"][k])
        for t in TASKS:
            require(
                valid(r["commitments"][t])
                if scores[t] is not None
                else r["commitments"][t] is None
            )
        if scores["ticket"] is not None:
            validate_ticket(scores["ticket"])
            by[m]["ticket"].append(scores["ticket"]["disjoint_v6"]["AP"])
        if scores["row"] is not None:
            validate_row(scores["row"])
            by[m]["row"].append(scores["row"]["module_macro"])
        if scores["traffic"] is not None:
            from v11.core import encode, sha

            require(
                sha(encode(obs["decisions"]["votes"][k])) == r["commitments"]["traffic"]
            )
            by[m]["traffic"].append(scores["traffic"]["mean_brier"])
    require(set(x["methods"]) == passed | {"linear"})
    return {
        "sessions": attempts,
        "responses_ok": len(passed),
        "valid_tokens_only": tokens,
        "session_status": dict(Counter(r["status"] for r in records.values())),
        "unfilled": ABSENT,
        "primary_vectors": by,
        "scope": "within vendor only; repeats do not add hardware samples",
        "host_flips": x["flips"],
        "host_unsafe": x["unsafe"],
        "host_errors": x["integrity_windows"],
        "posthoc_host_constant_half_brier": 0.25,
        "posthoc_host_constant_one_brier": 1 - sum(x["unsafe"]) / 108,
        "linear_brier": x["methods"]["linear"]["mean_brier"],
    }


def summary():
    require(engineering.verify())
    require(read(stimuli.RESULT) == stimuli.analyze())
    return {
        "version": "0.16.0",
        "review": registry(),
        "rechecked": sorted(TOP),
        "panel": collect(read(R / "pilot.json"), read(R / "host.json")),
        "field": field.verify(),
        "plant": plant.verify(),
        "active_replay": active.verify(),
        "cold_clear": devices.verify(),
        "engineering_replayed": True,
        "old_X16": "suspended",
        "X57": "admission",
        "enterprise": "pending",
        "jedec_coverage": None,
        "official_p1_remaining": ["B006", "B060", "B061", "B111"],
        "cross_vendor_confirmed": False,
        "rankable": False,
    }


def hashes():
    files = {
        p
        for path in (D, R, Path("tools/v16"))
        for p in path.iterdir()
        if p.is_file() and p != MANIFEST
    }
    files.update(Path("tests").glob("test_v16*.py"))
    files.update(Path("docs").glob("*-v16.zh.md"))
    files.update(Path(s) for s in read(D / "blind.json")["files"])
    files.update(
        Path(s)
        for s in [
            "results/v15/manifest.json",
            "data/v15/maps-labels.json",
            "results/v14/trace.json",
            "tools/v15/audit.py",
            "tools/v15/score_bounds.py",
            "tools/v15/burst.py",
            "tools/v15/burst.cpp",
            "tools/v15/burst.sv",
            "tools/v10/transfer.py",
            "tools/v4/latency.py",
            "tools/v4/transfer.py",
            "requirements-v16.txt",
        ]
    )
    return {str(p): digest(p) for p in sorted(files)}


def verify():
    require(read(MANIFEST) == hashes())
    require(read(R / "summary.json") == summary())
    return {
        "status": "verified",
        "files": len(hashes()),
        "priority": len(TOP),
        "enterprise": "pending",
        "rankable": False,
    }


if __name__ == "__main__":
    output(
        {"summary": summary, "hashes": hashes, "verify": verify}[
            sys.argv[1] if len(sys.argv) > 1 else "verify"
        ]()
    )

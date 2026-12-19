"""Cross-check the six actual commits, overlap and threshold arithmetic. No model dispatch."""

import sys
from collections import Counter
from pathlib import Path

from v6.seal import private, valid
from v11.core import bounded, digest, encode, output, read, require, sha

from v17 import field, replica, source, trial

D = trial.LOCK.parent
R = trial.R
KEYS = {f"{i}-{m}" for i, m in trial.ORDER}
CUSTODY = D / "custody.json"


def snapshots():
    seals = read(CUSTODY)
    require(set(seals["sessions"]) == KEYS)
    for p, h in seals["supplement_files"].items():
        require(digest(Path(p)) == h)
    for name in ("source", "raw_response"):
        require(
            len({r[name] for r in seals["sessions"].values() if valid(r[name])})
            == len(KEYS)
        )
    return seals["sessions"]


def receipts(meta, assets, prior=None):
    require(
        meta["lock"] == trial.check()
        and digest(assets) == meta["material"]
        and valid(meta["cache"])
    )
    if prior is not None:
        require(
            meta["supplement"] == replica.verify_lock()
            and meta["locked_ns"] > prior["locked_ns"]
        )
    rec = meta["records"]
    require(set(rec) == KEYS)
    end = 0
    for i in range(3):
        starts = []
        for m in trial.CONFIGS:
            k = f"{i}-{m}"
            r = rec[k]
            require(
                set(r)
                == {"status", "request", "seconds", "tokens", "receipt", "commit"}
                and r["status"] == "ok"
            )
            a = r["request"]
            require(
                a["round"] == i
                and a["model"] == m
                and a["ordinary"] is a["below80"] is True
                and a["credits"] is False
                and a["plan"] == meta["lock"]
            )
            require(
                0 < r["seconds"] <= 240
                and type(r["tokens"]) is int
                and 0 < r["tokens"] <= 64000
            )
            finish = a["start_ns"] + round(r["seconds"] * 1e9)
            require(end < a["start_ns"] < finish < meta["locked_ns"])
            starts.append(finish)
            if prior:
                require(
                    {key: v for key, v in r.items() if key != "commit"}
                    == {
                        key: v
                        for key, v in prior["records"][k].items()
                        if key != "commit"
                    }
                )
        end = max(starts)
    require(
        len({r["receipt"] for r in rec.values() if valid(r["receipt"])}) == len(KEYS)
    )
    require(all(valid(r["commit"]) for r in rec.values()))


def raw(root):
    # Check the original answer text and response bytes. Public SHA commitments are not
    # authority for a trial custodian's identity or the physical independence of a case.
    seals = snapshots()
    require(digest(root / "plan.json") == trial.check())
    for meta, assets, f in [
        (read(field.PRED), source.ASSETS, "blind-votes.json"),
        (read(replica.STAMP), source.SECOND, "replica-votes.json"),
    ]:
        receipts(meta, assets, read(field.PRED) if assets == source.SECOND else None)
        votes = read(root / f)
        require(set(votes) == KEYS)
        for k, r in meta["records"].items():
            q = read(root / (k + ".request"))
            res = read(root / (k + ".response"))
            require(
                valid(res["response_sha256"])
                and seals[k]
                == {
                    "raw_response": res["response_sha256"],
                    "source": sha(res["text"].encode()),
                }
            )
            require(
                r["request"] == q
                and sha(encode([q, res])) == r["receipt"]
                and r["commit"] == sha(encode(votes[k]))
            )
            require(
                len(votes[k]) == meta["n_before_join"]
                and all(bounded(p, 0, 1) for p in votes[k])
            )
            require(all(r[s] == res[s] for s in ("status", "seconds", "tokens")))


def validate_fixed(d, n, b):
    r, e, h, u = [
        d[k] for k in ("release", "miss", "false_hold", "unconfirmed_release")
    ]
    require(all(type(k) is int for k in (r, e, h, u)))
    require(0 <= e <= min(r, b) and 0 <= h == n - b - r + e and 0 <= u <= r - e)
    require(d["coverage"] == r / n and d["net"] == (r - 101 * e) / n)
    require(
        d["miss_rate"] == field.div(e, b)
        and d["risk"] == field.div(e, r)
        and d["silent_upper"] == field.div(e + u, r)
    )
    lo = (10000 * e + h) / (10201 * n)
    hi = (10201 * (e + h) + 10000 * (b - e) + r - e) / (10201 * n)
    p = d["mean_probability"]
    require((n - r) * field.TH / n - 1e-12 <= p <= (n - r + r * field.TH) / n + 1e-12)
    require(max(lo, (p - b / n) ** 2) - 1e-12 <= d["Brier"] <= hi + 1e-12)


def validate_profile(a, prob):
    n, b = a["n"], a["positive"]
    require(type(n) is int and type(b) is int and n > 0 and 0 <= b <= n)
    require(bounded(a["AP"], 1 / n, 1) if b else a["AP"] is None)
    require((a["fixed"] is not None) == prob)
    points = [(0, 0), (n, b)]
    if prob:
        validate_fixed(a["fixed"], n, b)
        points.append((n - a["fixed"]["release"], b - a["fixed"]["miss"]))
    for pct in field.BUDGETS:
        q = a["queues"][str(pct)]
        k = n * pct // 100
        hit = q["hits"]
        left, right = q["hit_range"]
        require(k == q["review"] and 0 <= left <= hit <= right <= min(k, b))
        require(
            q["precision"] == field.div(hit, k) and q["recall"] == field.div(hit, b)
        )
        points.append((k, hit))
    prev = (0, 0)
    for k, hit in sorted(points):
        require(-1e-9 <= hit - prev[1] <= k - prev[0] + 1e-9)
        prev = (k, hit)


def validate(methods, queues, n, b, second):
    require(
        set(methods)
        == set(queues)
        == KEYS | set(field.BASES) | ({"mature_count"} if second else set())
    )
    for k, v in methods.items():
        prob = k in KEYS or k in ("constant_1pct", "mature_count")
        a = v["all"]
        require((a["n"], a["positive"]) == (n, b))
        validate_profile(a, prob)
        for groups in (
            [v["early"], v["late"]],
            v["by_part"],
            list(v["by_month"].values()),
        ):
            for z in groups:
                validate_profile(z, prob)
            for name in ["n", "positive"]:
                require(sum(z[name] for z in groups) == a[name])
            if prob:
                for name in ["miss", "false_hold", "release", "unconfirmed_release"]:
                    require(sum(z["fixed"][name] for z in groups) == a["fixed"][name])
                for name in ["Brier", "mean_probability"]:
                    require(
                        abs(
                            sum(z["fixed"][name] * z["n"] for z in groups) / n
                            - a["fixed"][name]
                        )
                        < 1e-12
                    )
        q = queues[k]
        h = q["hits"]
        used = q["review"]
        require(
            0 <= h <= min(used, b)
            and used <= n // 20
            and q["release"] == n - used
            and q["miss"] == b - h
        )
        require(
            q["risk"] == (b - h) / (n - used)
            and q["precision"] == field.div(h, used)
            and q["recall"] == field.div(h, b)
        )
        require(
            q["risk"]
            <= q["silent_upper"]
            == (b - h + q["unconfirmed_release"]) / (n - used)
            <= 1
        )


def collisions(rows):
    c = Counter(tuple(r["x"]) for r in rows)
    both = Counter(tuple(r["x"]) for r in rows if r["y"])
    return {
        "vectors": len(c),
        "largest": max(c.values()),
        "nonunique_records": sum(v for v in c.values() if v > 1),
        "alarms_with_identical_negative": sum(b for k, b in both.items() if b < c[k]),
    }


def diagnostics():
    tickets = source.labels()
    data = [read(p) for p in (source.CACHE, source.SECOND_CACHE)]
    records = []
    for group, pin in zip(data, [field.PRED, replica.STAMP], strict=True):
        require(sha(encode(group)) == read(pin)["cache"])
        rows = field.attach([r for r in group if "x" in r], tickets)
        records.append(collisions(rows))
    from v17.source import SLICE, span

    seen = {a["id"] for group in data for a in group}
    future = []
    with source.directory() as z:
        for m in z.infolist():
            if not m.filename.startswith("type_A/sn_") or not m.filename.endswith(
                ".csv"
            ):
                continue
            if any(
                m.header_offset < span(j, 0, s) + (2 if s else 4) * SLICE
                and m.header_offset + m.compress_size + 2048 > span(j, 0, s)
                for j in range(8)
                for s in [False, True]
            ):
                continue
            future.append(sha(Path(m.filename).stem.encode()))
    require(not seen & set(future) and len(seen) == sum(map(len, data)))
    return {
        "features": records,
        "reserved_directory_only": len(future),
        "pin": sha(encode(sorted(future))),
        "unexposed": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["diagnostics"]:
        output(diagnostics())
    else:
        raw(private(sys.argv[1]))

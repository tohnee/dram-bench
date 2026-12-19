"""Offline verification of release statistics. Does not open the private records."""

from itertools import combinations
from pathlib import Path

from v6.seal import valid
from v11.core import bounded, digest, encode, read, require

from v18 import field, queue, sensitivity, source, trial

KEYS = {f"{r}-{m}" for r, m in trial.ORDER}


def integer(*entries):
    require(all(type(v) is int and v >= 0 for v in entries))


def receipts(meta, lock):
    pin = trial.check()
    require(meta["lock"] == lock["plan"] == pin and valid(meta["cache"]))
    require(lock["source"] == digest(Path("tools/v18/sensitivity.py")))
    require(meta["material"] == digest(source.ASSETS))
    asset = read(source.ASSETS)
    require(asset["url"] == source.URL)
    for (a, n, h), (expected, _) in zip(
        asset["ranges"], source.segments(), strict=True
    ):
        require(a == expected and n == source.SLICE and valid(h))
    require(set(meta["records"]) == set(lock["records"]) == KEYS)
    ts = lock["time_ns"]
    integer(ts, meta["locked_ns"], meta["n_before_join"])
    require(ts < meta["locked_ns"])
    stop = 0
    for i in range(3):
        ends = []
        for m in trial.CONFIGS:
            k = f"{i}-{m}"
            r = meta["records"][k]
            q = r["request"]
            integer(q["start_ns"], r["tokens"], q["round"])
            require(q["round"] == i and q["model"] == m and q["plan"] == pin)
            require(q["ordinary"] is q["below80"] is True and q["credits"] is False)
            require(
                r["status"] in ("ok", "invalid")
                and 0 < r["tokens"] <= 64000
                and bounded(r["seconds"], 1e-8, 240)
            )
            require(
                valid(r.get("commit")) if r["status"] == "ok" else "commit" not in r
            )
            expected = {key: r[key] for key in ("raw", "function", "receipt")}
            require(
                all(valid(v) for v in expected.values())
                and lock["records"][k] == expected
            )
            finish = q["start_ns"] + round(r["seconds"] * 1e9)
            require(stop < q["start_ns"] < finish < ts)
            ends.append(finish)
        stop = max(ends)
    require(len({r["raw"] for r in meta["records"].values()}) == len(KEYS))


def check_cost(x, panel, pct):
    n, b = panel["n"], panel["positive"]
    k = n * pct // 100
    h = x["hit"]
    silent = x["unobserved_released"]
    r = n - k
    integer(
        n,
        b,
        k,
        h,
        silent,
        x["n"],
        x["positive"],
        x["review"],
        x["released"],
        x["miss"],
        x["false_hold"],
    )
    require((x["n"], x["positive"], x["review"], x["released"]) == (n, b, k, r))
    require(h <= min(k, b) and x["miss"] == b - h and x["false_hold"] == k - h <= n - b)
    require(
        max(0, panel["no_tail_negative"] - (k - h))
        <= silent
        <= min(panel["no_tail_negative"], r - (b - h))
    )
    for key, num, denom in [
        ("miss_rate", b - h, b),
        ("precision", h, k),
        ("escape_rate", b - h, r),
        ("stress_escape", b - h + silent, r),
    ]:
        require(encode(x[key]) == encode(queue.ratio(num, denom)))
    l = x["warning_counts"]
    require(set(l) == {"1", "7", "30"})
    integer(*l.values())
    day, week, month = [l[d] for d in ("1", "7", "30")]
    require(h >= day >= week >= month and all(l[d] <= panel["available"][d] for d in l))
    if pct == 5:
        require(
            h <= panel["opportunity"]["max_hit"]
            and week <= panel["opportunity"]["max_week"]
        )
    md = x["median_days_detected"]
    avg = x["lead_days_per_alarm"]
    require((bounded(md, 0, 60) and md < 60) if h else md is None)
    if b:
        require(bounded(avg, 0, 60))
        # Each event contributes once. Undetected events contribute zero.
        require(
            day + 6 * week + 23 * month - 1e-8
            <= avg * b
            <= h + 6 * day + 23 * week + 30 * month + 1e-8
        )
    else:
        require(avg is None)


def check_panel(panel, keys):
    n, b = panel["n"], panel["positive"]
    items = panel["methods"]
    require(set(items) == keys | set(queue.BASE))
    avail = panel["available"]
    integer(n, b, panel["days"], panel["no_tail_negative"], *avail.values())
    require(
        n >= b >= avail["1"] >= avail["7"] >= avail["30"]
        and panel["no_tail_negative"] <= n - b
    )
    cap = panel["opportunity"]
    require(
        0
        <= cap["random_week"]
        <= cap["max_week"]
        <= min(avail["7"], cap["max_hit"]) + 1e-8
    )
    require(
        0
        <= cap["random_hit"]
        <= cap["max_hit"]
        <= min(n // 20, b - cap["alarms_no_slots"]) + 1e-8
    )
    for name, m in items.items():
        require(valid(m["review_digest"]) and set(m["costs"]) == {"1", "5", "10"})
        require(bounded(m["AP"], 0, 1) if b else m["AP"] is None)
        require(bounded(m["brier"], 0, 1) if name in keys and n else m["brier"] is None)
        for c in queue.CAPS:
            check_cost(m["costs"][str(c)], panel, c)
        primary = m["costs"]["5"]
        for base in ("count", "recent"):
            compare = m["vs_" + base]
            ctrl = items[base]["costs"]["5"]
            changed = compare["changed_reviews"]
            integer(changed)
            require(
                changed <= n // 20
                and (changed == 0)
                == (items[base]["review_digest"] == m["review_digest"])
            )
            for idx, denom in [("alarms", b), ("ge7", avail["7"])]:
                t = compare[idx]
                integer(*t.values())
                require(
                    sum(t.values()) == denom
                    and max(t["only_candidate"], t["only_control"]) <= changed
                )
                for label, k in [(primary, "only_candidate"), (ctrl, "only_control")]:
                    hit = (
                        label["hit"]
                        if idx == "alarms"
                        else label["warning_counts"]["7"]
                    )
                    require(hit == t["both"] + t[k])
            require(all(compare["ge7"][k] <= v for k, v in compare["alarms"].items()))


def check_stats(stats, panel, keys):
    require(
        stats["rankable"] is False
        and stats["eligible_early"] == panel["available"]["7"]
    )
    require(
        stats["custody"] == digest(sensitivity.CUSTODY)
        and stats["stamp"] == digest(field.STAMP)
    )
    require(set(stats["week_hits_tie_range"]) == set(panel["methods"]))
    for lo, hi in stats["week_hits_tie_range"].values():
        integer(lo, hi)
        require(lo <= hi <= panel["opportunity"]["max_week"])
    hits = {
        k: m["costs"]["5"]["warning_counts"]["7"] for k, m in panel["methods"].items()
    }
    totals = {"count": 3 * hits["count"]}
    for m in trial.CONFIGS:
        names = {f"{i}-{m}" for i in range(3)}
        if names <= keys:
            totals[m] = sum(hits[k] for k in sorted(names))
    require(set(stats["contrasts"]) == {"t", "part"})
    expected = {
        f"{b} minus {a}": totals[b] - totals[a] for a, b in combinations(totals, 2)
    }
    for table in stats["contrasts"].values():
        require(set(table) == set(expected))
        for k, r in table.items():
            n = r["discordant_groups"]
            integer(n)
            require(n <= stats["eligible_early"] and r["net_votes"] == expected[k])
            require(
                r["minimum_possible_p"] == min(1, 2 / 2**n)
                and bounded(r["p"], r["minimum_possible_p"], 1)
            )
        before = encode(table)
        sensitivity.correct(table)
        require(before == encode(table))


def verify():
    meta = read(field.STAMP)
    receipts(meta, read(sensitivity.CUSTODY))
    keys = {k for k, r in meta["records"].items() if r["status"] == "ok"}
    full = read(field.RESULT)
    require(
        full["stamp"] == digest(field.STAMP)
        and full["public"] is True
        and valid(full["row_pin"])
    )
    require(
        full["enterprise"] == "pending"
        and full["rankable"] is False
        and full["serial_overlap"] == 0
    )
    panels = full["panels"]
    require(set(panels) == {"all", "late", "new_part", "single_position"})
    main = panels["all"]
    integer(full["members"], full["prior"], *full["excluded"].values())
    require(
        full["members"] - sum(full["excluded"].values())
        == meta["n_before_join"]
        == main["n"] + full["prior"]
    )
    require(
        main["n"] == sum(full["memory"].values())
        and main["parts"]["groups"]
        == full["prior_parts_overlap"]
        + (panels["new_part"]["parts"] or {"groups": 0})["groups"]
    )
    for p in panels.values():
        require(p["positive"] <= main["positive"] and p["n"] <= main["n"])
        check_panel(p, keys)
    check_stats(read(sensitivity.RESULT), main, keys)
    return {
        "n": main["n"],
        "positive": main["positive"],
        "opportunity": main["opportunity"],
        "available": main["available"],
        "requests": len(KEYS),
        "valid": len(keys),
        "tokens": sum(s["tokens"] for s in meta["records"].values()),
        "providers": {
            "OpenAI": list(trial.CONFIGS),
            **dict.fromkeys(trial.plan()["vendors"][1:]),
        },
        "primary": {k: m["costs"]["5"] for k, m in main["methods"].items()},
    }

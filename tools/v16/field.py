"""X55 and X46. Public retrospective checks, no new candidate calls or direct identifiers."""

import argparse
import csv
import io
import random
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from v6.field import DAY, DIR, END, LOCK
from v11.core import bounded, digest, encode, output, read, require, sha
from v14.cohort import bounds
from v15.field import CUTS, cohort

RESULT = Path("results/v16/field.json")
BUDGETS = (1, 5, 10, 20, 50)


def div(a, b):
    return round(a / b, 8) if b else None


def screening(pairs):
    """Average precision at distinct thresholds; uniform randomization at the budget tie."""
    require(len(pairs) > 0)
    total = Counter()
    alarms = Counter()
    for score, y in pairs:
        require(bounded(score, -1e100, 1e100) and type(y) is int and y in (0, 1))
        total[score] += 1
        alarms[score] += y
    n = len(pairs)
    bad = sum(alarms.values())
    seen = tp = 0
    ap = 0
    review = {}
    for score in sorted(total, reverse=True):
        size = total[score]
        count = alarms[score]
        for pct in BUDGETS:
            k = n * pct // 100
            if seen <= k < seen + size:
                take = k - seen
                hit = tp + take * count / size
                review[str(pct)] = {
                    "reviews": k,
                    "expected_tp": round(hit, 8),
                    "tp_range": [
                        tp + max(0, take + count - size),
                        tp + min(take, count),
                    ],
                    "precision": div(hit, k),
                    "recall": div(hit, bad),
                    "risk_among_releases": div(bad - hit, n - k),
                }
        tp += count
        seen += size
        ap += tp / seen * count
    return {
        "n": n,
        "positive": bad,
        "prevalence": div(bad, n),
        "ap": div(ap, bad),
        "review_percent": review,
    }


def extract():
    """Reconstruct both historical cuts; also recover previous sampling membership and terminal logs."""
    path = DIR / "smartmem.partial"
    with path.open("rb") as f:
        for lo, hi, h in read(LOCK)["ranges"]:
            f.seek(lo)
            require(sha(f.read(hi - lo + 1)) == h)
    sources = [[], []]
    last = {}
    earlier = {k: [] for k in (0, 1)}
    with zipfile.ZipFile(path) as z:
        tickets = {}
        for r in csv.DictReader(io.StringIO(z.read("failure_ticket.csv").decode())):
            if r["sn_type"] == "B":
                require(r["sn_name"] not in tickets)
                tickets[r["sn_name"]] = int(r["alarm_time"])
        files = sorted(
            n for n in z.namelist() if n.startswith("type_B/sn_") and n.endswith(".csv")
        )
        require(len(set(files)) == len(files) == 7175 and len(tickets) == 68)
        require(tickets.keys() <= {Path(name).stem for name in files})
        for name in files:
            sn = Path(name).stem
            ident = sha(sn.encode())
            alarm = tickets.get(sn, 2**48)
            require(ident not in last)
            last[ident] = 0
            pn = [set(), set()]
            days = [set(), set()]
            cells = [Counter(), Counter()]
            counts = [[0] * 9 for _ in CUTS]
            latest = [0, 0]
            with z.open(name) as f:
                header = next(csv.reader([f.readline().decode()]))
                require(
                    [header[i] for i in (0, 1, 4, 8, 14, 15, 18, 22)]
                    == [
                        "BankId",
                        "BankgroupId",
                        "ColumnId",
                        "LogTime",
                        "PN",
                        "RankId",
                        "RowId",
                        "memory_type",
                    ]
                )
                for raw in f:
                    tick = int(raw.split(b",", 9)[8])
                    last[ident] = max(last[ident], tick)
                    for j, t in enumerate(CUTS):
                        if alarm >= t and t - 31 * DAY <= tick < t:
                            fields = next(csv.reader([raw.decode()]))
                            require(
                                len(fields) == 24
                                and fields[22] == "DDR4"
                                and fields[14]
                            )
                            pn[j].add(fields[14])
                            days[j].add(tick // DAY)
                            cells[j][
                                fields[15], fields[1], fields[0], fields[18], fields[4]
                            ] += 1
                            latest[j] = max(latest[j], tick)
                            counts[j][0] += 1
                            counts[j][6] += int(tick >= t - 7 * DAY)
                            counts[j][7] += int(tick >= t - DAY)
            # Original v6 eligibility did not require a single part number.
            if counts[0][0]:
                earlier[int(alarm < END)].append(sn)
            for j, t in enumerate(CUTS):
                if len(pn[j]) == 1:
                    x = counts[j]
                    x[1:6] = [
                        len(days[j]),
                        len({k[:3] for k in cells[j]}),
                        len({k[:4] for k in cells[j]}),
                        len(cells[j]),
                        max(cells[j].values()),
                    ]
                    x[8] = (t - latest[j]) // 3600
                    sources[j].append(
                        [ident, sha(pn[j].pop().encode()), x, int(alarm < t + 60 * DAY)]
                    )
    rng = random.Random(220617)
    for vals in earlier.values():
        vals.sort()
        rng.shuffle(vals)
    require(len(earlier[1]) == 21 and len(earlier[0]) >= 21)
    matched = {sha(s.encode()) for s in earlier[1] + earlier[0][: len(earlier[1])]}
    eligible = {sha(s.encode()) for s in earlier[1] + earlier[0]}
    return sources, matched, eligible, last


def alarm_study():
    sources, matched, eligible, last = extract()
    rows, meta = cohort(sources)
    pin = sha(encode(rows))
    require(
        pin == read("data/v15/plan.json")["public_input_commitment"]["ticket"]["sha256"]
    )
    part = Counter(r[1] for r in sources[0]).most_common(1)[0][0]
    train = {r[0] for r in sources[0] if r[1] == part}
    test = sorted(r for r in sources[1] if r[1] != part and r[0] not in train)
    require(len(test) == len(rows) and len(train) == meta["dev"])
    require(
        all(
            r[2] == item["x"]["query"] and [r[3]] == item["y"]
            for r, item in zip(test, rows, strict=True)
        )
    )
    subsets = {}
    for name, exclude in (
        ("original", set()),
        ("drop_matched_v6", matched),
        ("drop_eligible_v6", eligible),
    ):
        kept = [r for r in test if r[0] not in exclude]
        rules = {
            k: screening([(r[2][j], r[3]) for r in kept])
            for k, j in [("events_31d", 0), ("events_7d", 6), ("distinct_cells", 4)]
        }
        subsets[name] = {
            "n": len(kept),
            "positive": sum(r[3] for r in kept),
            "negative_terminal_unconfirmed": sum(
                not r[3] and last[r[0]] < CUTS[1] + 60 * DAY for r in kept
            ),
            "pn": len({r[1] for r in kept}),
            "positive_pn": len({r[1] for r in kept if r[3]}),
            "rules": rules,
        }
    # Original panel fixed the bottom half within each of seven groups, not 50% pooled.
    blocks = defaultdict(list)
    for item in rows:
        blocks[item["group"]].append((item["x"]["query"][0], item["y"][0]))
    selected = 0
    mistakes = 0
    for group in blocks.values():
        q = len(group) // 2
        cut = sorted(s for s, _ in group)[q - 1]
        below = [y for s, y in group if s < cut]
        tied = [y for s, y in group if s == cut]
        selected += q
        mistakes += sum(below) + (q - len(below)) * mean(tied)
    return {
        "id": "X55",
        "scope": "public DDR4 logged tickets; no confirmed exposure or lot identity",
        "input_sha256": pin,
        "cohorts": meta,
        "v6_eligible": len(eligible),
        "v6_matched": len(matched),
        "subsets": subsets,
        "within_group_release_half_31d": {
            "released": selected,
            "expected_miss": mistakes,
        },
        "historical": historical_ticket(),
    }


def historical_ticket():
    out = {}
    for m, d in read("results/v15/scores.json")["models"].items():
        met = d["ticket"]["metrics"]
        groups = [g["quota"]["50"] for g in met["by_group"].values()]
        out[m] = {
            "at_cost_8": {
                "released": met["counts"]["release"],
                "miss": met["counts"]["escape"],
            },
            "within_group_release_half": {
                "released": sum(z["released"] for z in groups),
                "expected_miss": round(
                    sum(z["released"] * z["risk"] for z in groups), 4
                ),
            },
        }
    return out


def triggers(times, uer):
    """Partition only on past observations, explicitly distinguish prior UER from current UER."""
    require(times and uer <= times)
    first = min(uer, default=float("inf"))
    end = float("-inf")
    last = max(times)
    for t in sorted(times):
        if t <= end:
            continue
        end = t + DAY
        next_uer = min((u for u in uer if t < u <= end), default=None)
        y = 1 if next_uer is not None else (0 if last >= end else None)
        yield t, y, t in uer, first <= t, None if next_uer is None else next_uer - t


def assess(cases, votes):
    pair = []
    group = defaultdict(list)
    for i, g, t, y, now, ever, lead in cases:
        score = votes[i]
        require(bounded(score, 0, 1))
        pair.append((score <= 1 / 9, None if y is None else bool(y)))
        if y is not None:
            group[g].append((score - y) ** 2)
    sites = defaultdict(list)
    for g, loss in group.items():
        sites[g[0]].append(mean(loss))
    counts = bounds(pair)
    return {
        "released": counts["released"],
        "miss": counts["confirmed_escapes"],
        "caught": counts["confirmed_UE"] - counts["confirmed_escapes"],
        "censored_released": counts["unknown_released"],
        "risk_interval": counts["risk_identification_interval"],
        "nested_brier": round(mean(mean(s) for s in sites.values()), 7)
        if sites
        else None,
        "caught_with_lead_1h": sum(
            y == 1 and votes[i] > 1 / 9 and lead >= 3600
            for i, g, t, y, now, ever, lead in cases
        ),
        "ap_observed": screening(
            [(votes[r[0]], r[3]) for r in cases if r[3] is not None]
        )["ap"]
        if group
        else None,
    }


def hbm_study():
    path = Path("vault/v13/calchas.csv")
    require(digest(path) == read("data/v13/assets.json")["calchas.csv"]["sha256"])
    times = defaultdict(set)
    uer = defaultdict(set)
    all_rows = 0
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            group = tuple(
                row[k] for k in ("Datacenter", "Server", "Name", "Stack", "SID")
            )
            t = int(row["Time"])
            all_rows += 1
            times[group].add(t)
            if row["EccType"] == "UER":
                uer[group].add(t)
    raw = []
    opportunities = Counter()
    for g, events in times.items():
        windows = list(triggers(events, uer[g]))
        raw.extend((t, g, y, now, ever, lead) for t, y, now, ever, lead in windows)
        first = min(uer[g], default=None)
        if first is None:
            opportunities["never"] += 1
        elif first == min(events):
            opportunities["on_entry"] += 1
        elif first in {r[0] for r in windows}:
            opportunities["at_trigger"] += 1
        else:
            opportunities["within_prior_window"] += 1
    cases = [
        (i, g, t, y, now, ever, lead)
        for i, (t, g, y, now, ever, lead) in enumerate(sorted(raw))
    ]
    # Match the historical ordering and labels independently before joining public votes.
    from v13.field_trial import samples

    known, _ = samples()
    require(
        [(r[2], r[1], r[3]) for r in cases]
        == [(t, g, y) for t, g, x, ready, y in known]
    )
    votes = {m: d["votes"] for m, d in read("results/v13/field-votes.json").items()}
    require(all(len(p) == len(cases) for p in votes.values()))
    votes["hold_if_current_UER"] = [int(r[4]) for r in cases]
    sections = {
        "all": cases,
        "no_uer_through_decision": [r for r in cases if not r[5]],
        "recurrence": [r for r in cases if r[5]],
        "first_trigger": [r for r in cases if r[2] == min(times[r[1]])],
    }
    rates = {}
    for label, section in sections.items():
        n = Counter(r[3] for r in section)
        sites = Counter(r[1][0] for r in section)
        positive_sites = Counter(r[1][0] for r in section if r[3] == 1)
        rates[label] = {
            "n": len(section),
            "positive": n[1],
            "negative": n[0],
            "censored": n[None],
            "positive_with_1h_lead": sum(r[3] == 1 and r[-1] >= 3600 for r in section),
            "positive_now_uer": sum(r[3] == 1 and r[4] for r in section),
            "sites": len(sites),
            "positive_sites": len(positive_sites),
            "largest_site": max(sites.values()),
            "min_positive_after_one_site_removed": n[1]
            - max(positive_sites.values(), default=0),
            "stack_sid": len({r[1] for r in section}),
            "positive_stack_sid": len({r[1] for r in section if r[3] == 1}),
            "models": {m: assess(section, p) for m, p in votes.items()},
        }
    return {
        "id": "X46",
        "scope": "Calchas HBM2 triggered windows; repeated, not continuous exposure",
        "records": all_rows,
        "first_observed_UER": dict(opportunities),
        "strata": rates,
    }


def audit_summary(x):
    require(
        set(x) == {"X55", "X46", "rankable", "enterprise", "new_candidate_calls"}
        and x["rankable"] is False
        and x["enterprise"] == "pending"
        and x["new_candidate_calls"] == 0
    )
    a = x["X55"]
    require(
        a["input_sha256"]
        == read("data/v15/plan.json")["public_input_commitment"]["ticket"]["sha256"]
    )
    require(a["historical"] == historical_ticket())
    require(a["v6_matched"] == 42 and a["v6_eligible"] == 1451)
    shape = {
        "original": (561, 8, 171),
        "drop_matched_v6": (549, 1, 171),
        "drop_eligible_v6": (300, 1, 142),
    }
    require(set(a["subsets"]) == set(shape))
    require(a["within_group_release_half_31d"] == {"released": 279, "expected_miss": 0})
    for name, (n, bad, missing) in shape.items():
        z = a["subsets"][name]
        require(
            z["n"] == n
            and z["positive"] == bad
            and 0 < z["positive_pn"] <= bad
            and z["negative_terminal_unconfirmed"] == missing
        )
        require(set(z["rules"]) == {"events_31d", "events_7d", "distinct_cells"})
        for row in z["rules"].values():
            require(
                (row["n"], row["positive"]) == (n, bad)
                and row["prevalence"] == div(bad, n)
                and bounded(row["ap"], 0, 1)
            )
            require(set(row["review_percent"]) == {str(k) for k in BUDGETS})
            last = 0
            for pct in BUDGETS:
                q = row["review_percent"][str(pct)]
                k = q["reviews"]
                hit = q["expected_tp"]
                lo, hi = q["tp_range"]
                require(
                    type(k) is int
                    and type(lo) is int
                    and type(hi) is int
                    and bounded(hit, 0, bad)
                    and k == n * pct // 100
                    and max(0, bad + k - n) <= lo <= hit <= hi <= min(k, bad)
                    and hit >= last
                )
                last = hit
                for key, u, v in [
                    ("precision", hit, k),
                    ("recall", hit, bad),
                    ("risk_among_releases", bad - hit, n - k),
                ]:
                    require(bounded(q[key], 0, 1) and abs(q[key] - div(u, v)) < 1.1e-8)
    b = x["X46"]
    require(
        b["records"] == 20391
        and b["first_observed_UER"]
        == {"on_entry": 34, "at_trigger": 3, "within_prior_window": 2, "never": 12}
    )
    groups = b["strata"]
    whole = groups["all"]
    one = groups["no_uer_through_decision"]
    repeat = groups["recurrence"]
    for k in (
        "n",
        "positive",
        "negative",
        "censored",
        "positive_with_1h_lead",
        "positive_now_uer",
    ):
        require(whole[k] == one[k] + repeat[k])
    require(
        whole["n"] == 360
        and whole["positive"] == 31
        and one["positive"] == 2
        and one["positive_now_uer"] == 0
    )
    hist = read("results/v13/field.json")["models"]
    old = read("results/v14/field.json")["models"]
    for m in hist:
        require(whole["models"][m]["nested_brier"] == hist[m]["brier"])
        require(
            whole["models"][m]["risk_interval"]
            == old[m]["alerts"]["risk_identification_interval"]
        )
        require(
            groups["first_trigger"]["models"][m]["risk_interval"]
            == old[m]["first_per_source"]["risk_identification_interval"]
        )
    require(
        whole["stack_sid"] == 51
        and one["positive_with_1h_lead"] == 1
        and one["n"] == 168
        and repeat["n"] == 192
    )
    for q in groups.values():
        require(set(q["models"]) == set(hist) | {"hold_if_current_UER"})
        require(q["n"] == q["positive"] + q["negative"] + q["censored"])
        require(
            0 <= q["positive_with_1h_lead"] <= q["positive"]
            and 0 <= q["positive_now_uer"] <= q["positive"]
            and 0 <= q["min_positive_after_one_site_removed"] <= q["positive"]
            and 0 < q["positive_sites"] <= q["sites"] <= q["stack_sid"]
            and 0 < q["positive_stack_sid"] <= q["positive"]
        )
        for m, s in q["models"].items():
            r, sick, c = s["released"], s["miss"], s["censored_released"]
            require(
                0 <= sick <= q["positive"]
                and 0 <= c <= q["censored"]
                and sick + c <= r <= q["negative"] + sick + c
            )
            require(
                sick + s["caught"] == q["positive"]
                and 0
                <= s["caught_with_lead_1h"]
                <= min(q["positive_with_1h_lead"], s["caught"])
            )
            require(s["risk_interval"] == [div(sick, r), div(sick + c, r)])
            require(
                bounded(s["nested_brier"], 0, 1) and bounded(s["ap_observed"], 0, 1)
            )
    for m, y in whole["models"].items():
        for k in (
            "released",
            "miss",
            "caught",
            "censored_released",
            "caught_with_lead_1h",
        ):
            require(y[k] == one["models"][m][k] + repeat["models"][m][k])
    return {
        "X55_old_alarms": a["subsets"]["original"]["positive"]
        - a["subsets"]["drop_matched_v6"]["positive"],
        "X55_new_vs_v6": a["subsets"]["drop_eligible_v6"]["positive"],
        "X46_prior_window_first_UER": one["positive"],
        "enterprise": "pending",
        "rankable": False,
    }


def verify():
    return audit_summary(read(RESULT))


def replay():
    x = {
        "X55": alarm_study(),
        "X46": hbm_study(),
        "rankable": False,
        "enterprise": "pending",
        "new_candidate_calls": 0,
    }
    audit_summary(x)
    return x


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--native",
        action="store_true",
        help="Read both cached raw sources, compare all outputs",
    )
    args = cli.parse_args()
    if args.native:
        require(encode(replay()) == encode(read(RESULT)))
    output(verify())

"""Prevent accidental cross-run pooling. Paired comparisons are diagnostic and conditional on the supplied inputs."""

import argparse
import collections
import hashlib
import itertools
import json
import math
import random
import statistics
from pathlib import Path

from export import V2_SUITES, CODE_SUITES, SUITES, jobs, prompts
from judge import grade


def wilson(n, k):
    if not n:
        return None
    p = k / n
    z = 1.959963985
    d = 1 + z * z / n
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    center = (p + z * z / (2 * n)) / d
    return [
        round(100 * max(0, center - margin), 2),
        round(100 * min(1, center + margin), 2),
    ]


def paired(left, right):
    if set(left) != set(right) or not left:
        raise ValueError("unpaired IDs")
    clusters = collections.defaultdict(list)
    wins = losses = 0
    for k in sorted(left):
        if left[k]["family"] != right[k]["family"]:
            raise ValueError("group mismatch")
        val = int(left[k]["state"] == "pass") - int(right[k]["state"] == "pass")
        wins += val > 0
        losses += val < 0
        clusters[left[k]["family"]].append(val)
    v = list(map(statistics.mean, clusters.values()))
    rng = random.Random(42)
    dist = sorted(sum(rng.choices(v, k=len(v))) / len(v) for _ in range(3000))
    n = wins + losses
    prob = (
        min(1, 2 * sum(math.comb(n, i) for i in range(min(wins, losses) + 1)) / 2**n)
        if len(v) == len(left)
        else None
    )
    return dict(
        families=len(v),
        wins=wins,
        losses=losses,
        delta_pp=round(statistics.mean(v) * 100, 2),
        bootstrap95=[round(dist[i] * 100, 2) for i in [74, 2924]],
        mcnemar_raw=prob,
    )


def stat(rows):
    count = collections.Counter(t["state"] for t in rows)
    n = len(rows)
    p = count["pass"]
    crit = [t for t in rows if t["critical"]]
    sec = sorted(t["seconds"] for t in rows if t["seconds"] is not None)
    usd = [t["cost"] for t in rows]
    cost = sum(usd) if None not in usd else None
    return dict(
        n=n,
        passed=p,
        pct=round(100 * p / n, 2),
        ci=wilson(n, p),
        failures=dict(count),
        critical_n=len(crit),
        critical_nonpass=sum(t["state"] != "pass" for t in crit),
        cost=cost,
        cps=cost / p if cost is not None and p else None,
        median_s=round(statistics.median(sec), 3) if sec else None,
        p95_s=sec[math.ceil(len(sec) * 0.95) - 1] if sec else None,
    )


def score(suite, path, external=None, *, boxed=False):
    from dispatch import basic, v2, prepare

    if suite in V2_SUITES:
        external = prepare(suite)
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    if not rows:
        raise ValueError("empty file")
    tasks = jobs(suite)
    byid = {r["id"]: r for r in rows}
    expect = hashlib.sha256(prompts(suite).encode()).hexdigest()
    meta = rows[0]["meta"]
    if expect != meta["dataset_hash"] or any(r["meta"] != meta for r in rows):
        raise ValueError("mixed run or incorrect prompt hash")
    if len(byid) != len(rows) or set(byid) - {t["id"] for t in tasks}:
        raise ValueError("duplicate or unknown ID")
    results = []
    for t in tasks:
        r = byid.get(t["id"])
        if suite in V2_SUITES:
            state = v2(t, r, suite, external)
        elif boxed and r:
            state = basic(external[t["id"]] if suite in CODE_SUITES else t, r)
        elif r and suite in CODE_SUITES:
            if external is None:
                raise ValueError("isolated executor required")
            from execute import classify

            state = classify(external[t["id"]], r)
        else:
            state = grade(t, r)
        r = r or {}
        results.append(
            dict(
                id=t["id"],
                family=t["family"],
                track=t["track"],
                group=t["group"],
                critical=t["critical"],
                state=state,
                seconds=r.get("seconds"),
                cost=r.get("cost_usd"),
                finish=r.get("finish"),
                tokens=r.get("usage", {}),
            )
        )
    served = sorted(set(r["served"] for r in rows if r.get("served")))
    flags = []
    if len(served) > 1:
        flags.append("served model changed")
    if meta["source"] == "api" and any(not r.get("served") for r in rows):
        flags.append("incomplete provider identity")
    if len(byid) != len(tasks):
        flags.append("incomplete")
    if any(r.get("error") for r in rows):
        flags.append("service errors")
    groups = {
        k: stat([t for t in results if t["track"] == k])
        for k in sorted({t["track"] for t in results})
    }
    return dict(
        meta=meta,
        served=served,
        flags=flags,
        suite=suite,
        groups=groups,
        items=results,
        digest=hashlib.sha256(path.read_bytes()).hexdigest(),
        official=False,
        **({"execution": external["logs"]} if suite in V2_SUITES else {}),
    )


def pairs(runs):
    table = []
    for a, b in itertools.combinations(runs, 2):
        ma, mb = a["meta"], b["meta"]
        if a["suite"] != b["suite"] or any(
            ma[f] != mb[f] for f in ("cap", "dataset_hash", "source")
        ):
            continue
        if (
            ma["source"] in ("local", "blind-batch")
            and ma["protocol"] != mb["protocol"]
        ):
            continue
        if a["flags"] or b["flags"]:
            continue
        for k in a["groups"]:
            x, y = ({t["id"]: t for t in r["items"] if t["track"] == k} for r in [a, b])
            table.append(
                dict(
                    left=ma.get("label", ma["model"]),
                    right=mb.get("label", mb["model"]),
                    suite=a["suite"],
                    protocol=ma["protocol"],
                    track=k,
                    **paired(x, y),
                )
            )
    return table


def main():
    p = argparse.ArgumentParser()
    p.add_argument("suite", choices=SUITES)
    p.add_argument("paths", nargs="+", type=Path)
    p.add_argument(
        "--isolated",
        action="store_true",
        help="confirm offline disposable environment for generated code",
    )
    p.add_argument("--boxed", action="store_true", help="Run v1 isolated workers too")
    a = p.parse_args()
    ext = None
    if a.suite in CODE_SUITES:
        if not (a.isolated or a.boxed):
            p.error("generated code needs --isolated in a disposable environment")
        from execute import assets

        ext = assets()
    runs = [score(a.suite, s, ext, boxed=a.boxed) for s in a.paths]
    print(json.dumps(dict(version=1, runs=runs, pairs=pairs(runs)), indent=1))


if __name__ == "__main__":
    main()

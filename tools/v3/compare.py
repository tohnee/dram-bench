#!/usr/bin/env python3
"""SiliconBench v1.0, fixed public results. Run with Python >=3.9, standard library only.
No network, no model calls. Equality of repo-level label assignments under null
is an assumption. CSV columns with _pp use percentage points, others counts or p values.
"""

import csv
from collections import Counter, defaultdict
import hashlib
import json
from math import comb
from pathlib import Path

BASE = Path("vault/v3/board")
COMMIT = "719f93cdf9b9b2a86eff3c30a26b95333a4a88ee"
URL = f"https://github.com/siliconbench/siliconbench.github.io/tree/{COMMIT}/data/v1.0"


def read(name, sha):
    data = (BASE / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(f"{name} differs from pinned snapshot: {URL}")
    return json.loads(data)


def save(name, rows):
    with (Path("results/v3") / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def exact_binom(w, l):
    n = w + l
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(w, l) + 1)) / (2**n))


def repo_test(groups):
    """Within each repo flip labels together. Integer convolution gives exact tails."""
    counts = {0: 1}
    for _, diff in groups:
        nxt = defaultdict(int)
        for s, n in counts.items():
            nxt[s + diff] += n
            nxt[s - diff] += n
        counts = nxt
    assert sum(counts.values()) == 2 ** len(groups)
    obs = abs(sum(d for _, d in groups))
    return sum(n for s, n in counts.items() if abs(s) >= obs) / (2 ** len(groups))


def repo_boot(groups):
    """Exact enumeration of the empirical cluster bootstrap via discrete convolutions.
    Quantiles are discrete inverse CDFs. Coverage is approximate, intervals pointwise.
    Each draw contributes (number of tasks in repo, net wins in repo).
    """
    pool = Counter(groups)
    counts = {(0, 0): 1}
    for _ in groups:
        nxt = defaultdict(int)
        for (size, d), freq in pool.items():
            for (s, net), n in counts.items():
                nxt[s + size, net + d] += n * freq
        counts = nxt
    total = len(groups) ** len(groups)
    assert sum(counts.values()) == total
    mass = 0
    ans = []
    for point, n in sorted((100 * d / s, n) for (s, d), n in counts.items()):
        mass += n
        while len(ans) < 2 and mass * 40 >= (1, 39)[len(ans)] * total:
            ans.append(point)
        if len(ans) == 2:
            return ans
    raise ValueError("quantile missing")


def holm(rows, key):
    prev = 0.0
    for i, r in enumerate(sorted(rows, key=lambda x: x[key])):
        prev = min(1.0, max(prev, r[key] * (len(rows) - i)))
        r[key + "_holm"] = prev


def main():
    tasks = read(
        "tasks.json", "3ea3099338779a566c487790d39b80c59c353f07798306434b075500c02c9bca"
    )
    board = read(
        "leaderboard.json",
        "e0d0798490a46032ac8d3b0d89488432e53d13238a8368e952b3ec8efd9e7593",
    )
    models, meta = board["models"], board["summary"]
    n = len(tasks)
    assert len({t["id"] for t in tasks}) == n == 94 and len(models) == 11
    assert models[0]["id"] == "gpt-6.3-astra" and all(
        m["effort"] == "high" for m in models
    )
    assert all(
        len(t["pass"]) == len(models) and set(t["pass"]) <= {0, 1} for t in tasks
    )
    assert Counter(t["repo"] for t in tasks) == dict(meta["repos_list"])
    assert len(set(t["repo"] for t in tasks)) == 30
    for k, m in enumerate(models):
        assert sum(t["pass"][k] for t in tasks) == m["pass"]
        for typ, correct in m["types"].items():
            assert sum(t["pass"][k] for t in tasks if t["type"] == typ) == correct
    rows = []
    detail = []
    for k, m in enumerate(models[1:], 1):
        pairs = Counter((t["pass"][0], t["pass"][k]) for t in tasks)
        w, l = pairs[1, 0], pairs[0, 1]
        groups = []
        for repo in sorted(set(t["repo"] for t in tasks)):
            diffs = [t["pass"][0] - t["pass"][k] for t in tasks if t["repo"] == repo]
            groups.append((len(diffs), sum(diffs)))
            detail.append(
                dict(
                    opponent=m["name"],
                    repo=repo,
                    count=len(diffs),
                    astra_only=diffs.count(1),
                    other_only=diffs.count(-1),
                    net=sum(diffs),
                )
            )
        assert w - l == models[0]["pass"] - m["pass"] == sum(x[1] for x in groups)
        lo, hi = repo_boot(groups)
        r = dict(
            opponent=m["name"],
            n=n,
            astra_pass=models[0]["pass"],
            other_pass=m["pass"],
            astra_only=w,
            other_only=l,
            both_pass=pairs[1, 1],
            both_fail=pairs[0, 0],
            diff_pp=100 * (w - l) / n,
            ci95_low_pp=lo,
            ci95_high_pp=hi,
            p_repo=repo_test(groups),
            p_mcnemar=exact_binom(w, l),
        )
        rows.append(r)
    for key in ["p_repo", "p_mcnemar"]:
        holm(rows, key)
    for r in rows:
        print(
            "{opponent:26} {astra_only:2}:{other_only:<2}  {diff_pp:+6.2f}  [{ci95_low_pp:+6.2f}, {ci95_high_pp:+6.2f}]  p={p_repo:.6g}  Holm={p_repo_holm:.6g}".format(
                **r
            )
        )
    save("comparisons.csv", rows)
    save("by_repo.csv", detail)
    save(
        "matrix.csv",
        [
            dict(
                task=t["id"],
                repository=t["repo"],
                problem_type=meta["type_labels"][t["type"]],
                title=t["title"],
                **{m["name"]: t["pass"][i] for i, m in enumerate(models)},
            )
            for t in tasks
        ],
    )
    return rows


if __name__ == "__main__":
    main()

"""Strict necessary loss bounds and threshold/volume consistency for v15."""

from itertools import pairwise
from statistics import mean

from v11.core import bounded, require


def near(x, y):
    require(
        bounded(x, -1000, 1000) and bounded(y, -1000, 1000) and abs(x - y) <= 1.1e-8
    )


def check(z):
    c = z["counts"]
    parts = list(z["by_group"].values())
    for b in parts + [c]:
        n, y, r, e, h = [b[k] for k in ("n", "bad", "release", "escape", "safe_held")]
        require(all(type(k) is int for k in (n, y, r, e, h)))
        require(
            n > 0 and 0 <= r <= n and 0 <= e <= min(y, r) and 0 <= h == n - y - r + e
        )
        for key, num, den in [
            ("miss_bad", e, y),
            ("risk_released", e, r),
            ("false_hold", h, n - y),
            ("coverage", r, n),
            ("utility", r - 9 * e, n),
        ]:
            if den:
                near(b[key], num / den)
            else:
                require(b[key] is None)
        # y=1 & released implies loss >=(8/9)^2. y=0 & held implies loss > (1/9)^2.
        lo = (64 * e + h) / (81 * n)
        hi = (81 * (e + h) + 64 * (y - e) + r - e) / (81 * n)
        require(bounded(b["brier"], 0, 1) and lo - 5.1e-9 <= b["brier"] <= hi + 5.1e-9)
    for k in ("n", "bad", "release", "escape", "safe_held"):
        require(c[k] == sum(t[k] for t in parts))
    near(c["brier"], sum(t["brier"] * t["n"] for t in parts) / c["n"])
    for k in ("brier", "utility", "risk_half", "coverage"):
        near(z["macro"][k], mean(t[k] for t in parts))
    for pct in (25, 50, 75):
        for b in parts:
            q = b["quota"][str(pct)]
            size = b["n"] * pct // 100
            require(size == q["released"] > 0)
            floor = max(0, b["bad"] + size - b["n"]) / size
            require(floor - 5.1e-9 <= q["risk"] <= min(1, b["bad"] / size) + 5.1e-9)
            near(q["minimum_possible_risk"], floor)
            near(q["avoidable_risk"], q["risk"] - floor)
            if pct == 50:
                near(q["risk"], b["risk_half"])
        require(bounded(z["foregone_risk"][str(pct)], 0, 1))
        near(
            z["foregone_risk"][str(pct)],
            mean(t["quota"][str(pct)]["avoidable_risk"] for t in parts),
        )
    for b in parts:
        n = b["n"]
        require(type(b["ties"]) is int and 0 <= b["ties"] < n)
        require(b["diagnostic_only_if_perfect"] is (b["brier"] == 0))
        # Prefixes of the same ranking must be nested, including the
        # threshold-selected subset. Expected ties retain this property.
        points = [(0, 0), (b["release"], b["escape"]), (n, b["bad"])]
        for q in b["quota"].values():
            size = q["released"]
            require(type(size) is int)
            points.append((size, q["risk"] * size))
        points.sort()
        margin = n * 1.1e-8
        for (i, x), (j, y) in pairwise(points):
            require(-margin <= y - x <= j - i + margin)
    last = (c["n"], c["bad"], c["n"] - c["bad"])
    for cost in [4, 8, 32, 100]:
        y = z["costs"][str(cost)]
        r, e = y["released"], y["escaped"]
        require(
            type(r) is type(e) is int
            and 0 <= e <= r
            and all(x <= p for x, p in zip((r, e, r - e), last))
        )
        last = (r, e, r - e)
        near(y["utility"], (r - (1 + cost) * e) / c["n"])
        if cost == 8:
            require((r, e) == (c["release"], c["escape"]))

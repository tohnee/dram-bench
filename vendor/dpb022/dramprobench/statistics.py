from __future__ import annotations

import math
import random
from collections import defaultdict
from statistics import mean
from typing import Any, Iterable


def wilson_interval(successes: int, trials: int, z: float = 1.959963984540054) -> dict[str, float | int | None]:
    """Return a two-sided Wilson score interval for a binomial proportion."""
    if trials < 0 or successes < 0 or successes > trials:
        raise ValueError("require 0 <= successes <= trials")
    if trials == 0:
        return {"successes": successes, "trials": trials, "estimate": None, "lower": None, "upper": None}
    p = successes / trials
    z2 = z * z
    denominator = 1.0 + z2 / trials
    center = (p + z2 / (2.0 * trials)) / denominator
    margin = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * trials)) / trials) / denominator
    return {
        "successes": successes,
        "trials": trials,
        "estimate": round(p, 8),
        "lower": round(max(0.0, center - margin), 8),
        "upper": round(min(1.0, center + margin), 8),
    }


def minimum_zero_failure_trials(maximum_upper_bound: float, z: float = 1.959963984540054) -> int:
    """Smallest n whose Wilson upper bound after zero failures is within the requested rate."""
    if not 0.0 < maximum_upper_bound < 1.0:
        raise ValueError("maximum_upper_bound must be in (0, 1)")
    # With zero observed failures, the Wilson upper bound simplifies to
    # z² / (n + z²). Solve it directly and guard against floating-point edges.
    z2 = z * z
    trials = max(1, math.ceil(z2 * (1.0 - maximum_upper_bound) / maximum_upper_bound))

    def upper(n: int) -> float:
        return z2 / (n + z2)

    while upper(trials) > maximum_upper_bound:
        trials += 1
    while trials > 1 and upper(trials - 1) <= maximum_upper_bound:
        trials -= 1
    return trials


def cluster_bootstrap_interval(
    rows: Iterable[dict[str, Any]],
    *,
    score_key: str = "score",
    cluster_key: str = "family",
    resamples: int = 2000,
    seed: int = 20260723,
) -> dict[str, Any]:
    """
    Bootstrap whole source/template families, not individual parameterized cases.

    This avoids pretending that repeated seeds from one generator family are
    independent benchmark evidence.
    """
    clusters: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        cluster = str(row.get(cluster_key) or "")
        if not cluster:
            continue
        clusters[cluster].append(float(row[score_key]))
    names = sorted(clusters)
    if len(names) < 2:
        return {
            "available": False,
            "reason": "at least two independent clusters are required",
            "clusters": len(names),
            "resamples": resamples,
        }
    cluster_means = {name: mean(clusters[name]) for name in names}
    rng = random.Random(seed)
    draws: list[float] = []
    for _ in range(resamples):
        sampled = [rng.choice(names) for _ in names]
        draws.append(mean(cluster_means[name] for name in sampled))
    draws.sort()

    def percentile(q: float) -> float:
        position = q * (len(draws) - 1)
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        if lower == upper:
            return draws[lower]
        fraction = position - lower
        return draws[lower] * (1.0 - fraction) + draws[upper] * fraction

    return {
        "available": True,
        "cluster_key": cluster_key,
        "clusters": len(names),
        "resamples": resamples,
        "estimate_percent": round(100.0 * mean(cluster_means.values()), 3),
        "lower_95_percent": round(100.0 * percentile(0.025), 3),
        "upper_95_percent": round(100.0 * percentile(0.975), 3),
    }


def capability_domain_cells(
    rows: Iterable[dict[str, Any]],
    *,
    minimum_independent_families: int = 3,
) -> dict[str, dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(str(row["domain"]), str(row["capability"]))].append(row)
    cells: dict[str, dict[str, Any]] = {}
    for (domain, capability), items in sorted(grouped.items()):
        families = {
            str(item.get("family_independence_group") or item.get("family") or "")
            for item in items
            if item.get("family_independence_group") or item.get("family")
        }
        score = round(100.0 * mean(float(item["score"]) for item in items), 3)
        reportable = len(families) >= minimum_independent_families
        cells[f"{domain}:{capability}"] = {
            "domain": domain,
            "capability": capability,
            "cases": len(items),
            "independent_families": len(families),
            "score_percent": score if reportable else None,
            "diagnostic_score_percent": score,
            "reportable": reportable,
            "suppression_reason": None
            if reportable
            else f"requires at least {minimum_independent_families} independent families",
        }
    return cells

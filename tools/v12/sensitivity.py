"""Post-hoc diagnostics on the complete public v12 panel. No calls, hidden inputs or regrading.

Differences are percentage points of the published normalized capture score.
Deletion removes observations from the summary only. It neither refits the model nor
removes corresponding training examples from already completed guest calls.
"""

from collections import Counter
from fractions import Fraction
from itertools import combinations
from statistics import mean

from v11.core import bounded, digest, output, read, require

from v12 import panel, statistics12
from v12.events import MODELS, TASKS, R


def p_floor(n):
    """Smallest attainable two-sided exact sign-flip p with n nonzero units."""
    require(type(n) is int and n >= 0)
    return Fraction(1, 2 ** max(n - 1, 0))


def first_rejection_count(family, alpha=Fraction(1, 20)):
    require(type(family) is int and family > 0 and 0 < alpha < 1)
    n = 1
    while family * p_floor(n) > alpha:
        n += 1
    return n


def pp(q):
    return round(float(100 * q), 8)


def contrast(left, right, vendors):
    """Positive values favor left. Retain decimal ties as published, without float noise."""
    require(len(left) == len(right) == len(vendors) > 1 and len(set(vendors)) > 1)
    require(all(bounded(t, 0, 1) for seq in (left, right) for t in seq))
    d = [Fraction(str(a)) - Fraction(str(b)) for a, b in zip(left, right, strict=True)]
    overall = mean(d)
    groups = {
        v: [x for x, g in zip(d, vendors, strict=True) if g == v]
        for v in sorted(set(vendors))
    }
    total = sum(d)
    without = [(total - x) / (len(d) - 1) for x in d]
    return {
        "module_weighted_pp": pp(overall),
        "equal_vendor_pp": pp(mean(mean(xs) for xs in groups.values())),
        "higher": sum(x > 0 for x in d),
        "lower": sum(x < 0 for x in d),
        "equal": d.count(0),
        "by_vendor_pp": {v: pp(mean(xs)) for v, xs in groups.items()},
        "omit_vendor_pp": {
            v: pp((total - sum(xs)) / (len(d) - len(xs))) for v, xs in groups.items()
        },
        "omit_one_module_pp": {
            "min": pp(min(without)),
            "max": pp(max(without)),
            "reversals": sum(x * overall < 0 for x in without),
        },
    }


def dispersion(scores):
    require(len(scores) > 1 and len(scores[0]) > 0)
    spans = [max(q) - min(q) for q in zip(*scores, strict=True)]
    return {
        "n": len(spans),
        "exact_score_ties": spans.count(0),
        "spread_positive": sum(x > 0 for x in spans),
        "spread_at_least_1pp": sum(x >= Fraction(1, 100) for x in spans),
        "spread_at_least_5pp": sum(x >= Fraction(1, 20) for x in spans),
        "max_spread_pp": pp(max(spans)),
    }


def report():
    plan = read(panel.PLAN)
    raw = read(R / "panel.json")
    bank = read(R / "bank.json")
    primary = statistics12.analyze(raw, plan)
    require(all(t["complete_panel"] for t in primary["tasks"].values()))
    vendors = plan["tasks"]["bank"]["groups"]
    controls = plan["tasks"]["bank"]["control"]
    scores = {m: raw["models"][m]["bank"]["points"] for m in MODELS}
    choices = bank["predictions"]
    require(set(choices) == set(MODELS) and bank["modules"] == len(vendors))
    require(sorted(set(vendors)) == bank["observed_vendors"])
    for m, answers in choices.items():
        meta = raw["models"][m]["bank"]
        require(
            meta["invalid"] == meta["unstable"] == 0 and len(answers) == len(vendors)
        )
        require(
            all(
                type(z) == list
                and len(z) == 2
                and all(type(t) == int for t in z)
                and 0 <= z[0] < z[1] < 8
                for z in answers
            )
        )
    task_diagnostics = {}
    for k in TASKS:
        vectors = [
            [Fraction(str(v)) for v in raw["models"][m][k]["points"]] for m in MODELS
        ]
        a = primary["tasks"][k]
        info = dispersion(vectors)
        require(info["spread_positive"] == a["different"])
        task_diagnostics[k] = dict(
            **info, all_perfect=a["all_perfect"], all_zero=a["all_zero"]
        )
    pairs = []
    for a, b in combinations(MODELS, 2):
        require(
            all(
                u != v or x == y
                for u, v, x, y in zip(
                    choices[a], choices[b], scores[a], scores[b], strict=True
                )
            )
        )
        (p,) = [p for p in primary["pairs"] if p["left"] == a and p["right"] == b]
        nz = [k for k, x in p["task_deltas"].items() if x != 0]
        require(p["matched"] == len(TASKS) and p["p"] >= p_floor(len(nz)))
        pairs.append(
            {
                "left": a,
                "right": b,
                "nonzero_tasks": nz,
                "p_floor_given_nonzero_count": float(p_floor(len(nz))),
                "observed_p": p["p"],
                "observed_holm": p["holm"],
                "bank_choice_disagreements": sum(
                    x != y for x, y in zip(choices[a], choices[b], strict=True)
                ),
                "bank": contrast(scores[a], scores[b], vendors),
            }
        )
    family = len(pairs)
    floor = p_floor(len(TASKS))
    return {
        "post_hoc": True,
        "rankable": False,
        "enterprise": "pending",
        "sources_sha256": {
            str(f): digest(f) for f in (panel.PLAN, R / "panel.json", R / "bank.json")
        },
        "scope": "Complete trial only. Published points and bank choices. No labels, held-out reserve, calls or new scoring.",
        "limitations": [
            "Four shared prompts, one program per model per task. Cases are dependent probes. Three OpenAI models do not estimate cross-provider differences.",
            "Equal scores need not imply identical predictions. Exact-match tasks can saturate. Stochastic swap labels need not be identifiable from finite observations.",
            "Bank score is relative to the best two banks, not total error coverage. Results condition on positive target counts and matched settings.",
            "Overlapping training sets across three vendor folds. Omissions reaverage existing scores without refitting or removing training examples. Ranges are not confidence intervals.",
            "Thresholds of 1 and 5 percentage points are descriptive, not prespecified practical margins. No new hypothesis tests. A p-value of one does not establish equivalence.",
            "Theoretical granularity assumes exchangeable task signs under the null. Reaching a rejection threshold does not guarantee power or representativeness.",
        ],
        "dispersion": task_diagnostics,
        "inference": {
            "task_units": len(TASKS),
            "pair_family": family,
            "alpha": 0.05,
            "two_sided_p_floor_all_tasks_nonzero": float(floor),
            "first_holm_adjusted_p_floor": float(min(1, family * floor)),
            "min_nonzero_tasks_for_unadjusted_rejection": first_rejection_count(1),
            "min_nonzero_tasks_for_first_holm_rejection": first_rejection_count(family),
        },
        "pairs": pairs,
        "bank": {
            "direction": "model minus control, or left minus right, in percentage points",
            "vendor_sizes": dict(Counter(vendors)),
            "control": "Two largest observed 70 C, 1536 ms mean counts, ties by index",
            "control_mean": mean(controls),
            "versus_control": {
                m: contrast(scores[m], controls, vendors) for m in MODELS
            },
        },
    }


if __name__ == "__main__":
    output(report())

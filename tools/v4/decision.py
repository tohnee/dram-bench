"""Offline preregistered two-model diagnostic. No model calls or production grant."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import fmean
import sys

VERSION = "dram-paired-0.4"
OUTCOMES = {
    "pass", "fail", "critical_failure", "abstain", "no_answer",
    "model_timeout", "tool_error", "violation",
}
UNKNOWN = {"missing_record", "tool_error"}
UNRESOLVED_RISK = {"critical_failure", "no_answer", "abstain", "model_timeout", "violation"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(item, names):
    require(type(item) is dict and set(item) == set(names.split()), "unexpected or missing field")


def is_hash(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def digest(data):
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def read(path):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate JSON key")
        return result

    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)


def freeze(plan):
    fields(plan, "version cohort sampling_reviewed protocol_sha256 candidate baseline "
                 "policy excluded cases")
    require(plan["version"] == VERSION, "wrong protocol version")
    require(plan["cohort"] in ("synthetic", "public", "sealed"), "unknown cohort")
    require(type(plan["sampling_reviewed"]) is bool, "invalid sampling declaration")
    require(is_hash(plan["protocol_sha256"]), "missing protocol hash")
    for role in ("candidate", "baseline"):
        label = plan[role]
        require(type(label) is str and label.strip() == label and label.isprintable()
                and 0 < len(label) <= 256, "invalid model label")
    require(plan["candidate"].casefold() != plan["baseline"].casefold(), "same models")

    p = plan["policy"]
    fields(p, "alpha comparisons min_families min_critical_families min_pass min_gain max_risk")
    for key in ("comparisons", "min_families", "min_critical_families"):
        require(type(p[key]) is int and 0 < p[key] <= 10**9, "invalid count: " + key)
    for key in ("alpha", "min_pass", "min_gain", "max_risk"):
        require(type(p[key]) in (float, int) and 0 <= p[key] <= 1, "invalid rate: " + key)
    require(0 < p["alpha"] < .5 and p["alpha"] / (3 * p["comparisons"]) > 0
            and 0 < p["max_risk"] < 1, "invalid confidence or risk limit")

    require(type(plan["excluded"]) is list and type(plan["cases"]) is list
            and plan["cases"], "invalid population")
    seen, excluded = set(), set()
    for split in ("excluded", "cases"):
        for row in plan[split]:
            fields(row, "id source_family" if split == "excluded" else "id source_family critical")
            key, family = row["id"], row["source_family"]
            require(is_hash(key) and is_hash(family), "non-digest case or family")
            require(key not in seen, "duplicate or exposed case")
            seen.add(key)
            if split == "excluded":
                excluded.add(family)
            else:
                require(family not in excluded, "exposed source family")
                require(type(row["critical"]) is bool, "invalid risk opportunity")
    return digest(plan)


def upper_risk(k, n, tail):
    """One-sided exact binomial upper limit, conditional on iid risk families."""
    if n == 0:
        return None
    if k == n:
        return 1.0
    if k == 0:
        return -math.expm1(math.log(tail) / n)
    # CDF(k; n, p) decreases in p. For p >= k/n terms peak at k or later.
    log_choose = math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
    low, high = k / n, 1.0
    for _ in range(60):
        p = (low + high) / 2
        if p == high or p == low:
            break
        term = total = 1.0
        for j in range(k, 0, -1):
            term *= (j / (n - j + 1)) * ((1 - p) / p)
            total += term
            if term == 0:
                break
        log_cdf = log_choose + k * math.log(p) + (n - k) * math.log1p(-p) + math.log(total)
        if log_cdf > math.log(tail):
            low = p
        else:
            high = p
    return high


def evaluate(plan, candidate, baseline, expected):
    locked = freeze(plan)
    require(locked == expected, "plan changed since independent freeze")
    population = {r["id"]: r for r in plan["cases"]}
    families = defaultdict(list)
    for key, row in population.items():
        families[row["source_family"]].append(key)
    risk = [[key for key in ids if population[key]["critical"]] for ids in families.values()]
    risk = [ids for ids in risk if ids]
    p = plan["policy"]
    tail = p["alpha"] / (3 * p["comparisons"])
    report = dict(plan_sha256=locked, protocol_sha256=plan["protocol_sha256"],
                  cohort=plan["cohort"], policy=p, cases=len(population),
                  families=len(families), critical_cases=sum(map(len, risk)),
                  critical_families=len(risk), one_sided_tail=tail,
                  production_authorized=False, bounds=None)
    evidence, outcomes = set(), {}
    reasons = []
    if plan["cohort"] != "sealed":
        reasons.append("not_sealed")
    if not plan["sampling_reviewed"]:
        reasons.append("sampling_not_reviewed")
    if len(families) < p["min_families"]:
        reasons.append("few_families")
    if len(risk) < p["min_critical_families"]:
        reasons.append("few_critical_families")

    for role, run in (("candidate", candidate), ("baseline", baseline)):
        fields(run, "plan_sha256 protocol_sha256 model rows")
        require(run["plan_sha256"] == locked and run["protocol_sha256"] == plan["protocol_sha256"]
                and run["model"] == plan[role], "different model, plan or protocol")
        require(type(run["rows"]) is list, "rows must be a list")
        data = {}
        for row in run["rows"]:
            fields(row, "id outcome evidence_sha256")
            key, state, h = row["id"], row["outcome"], row["evidence_sha256"]
            require(is_hash(key) and key in population and key not in data, "unknown or duplicate case")
            require(type(state) is str and state in OUTCOMES, "unknown outcome")
            require(is_hash(h) and h not in evidence, "missing or repeated evidence envelope")
            evidence.add(h)
            data[key] = state
            if state == "critical_failure" and not population[key]["critical"]:
                reasons.append(role + "_unplanned_critical_failure")
        states = {key: data.get(key, "missing_record") for key in population}
        outcomes[role] = states
        counts = Counter(states.values())
        if counts["violation"]:
            reasons.append(role + "_violation")
        if UNKNOWN.intersection(counts):
            reasons.append(role + "_incomplete")

        def rate(accepted):
            return fmean(fmean(states[k] in accepted for k in ids) for ids in families.values())

        def events(bad):
            return sum(any(states[k] in bad for k in ids) for ids in risk)

        report[role] = dict(
            model=run["model"], run_sha256=digest(run), counts=dict(counts),
            family_pass_range=[rate({"pass"}), rate({"pass"} | UNKNOWN)],
            observed_critical_failures=counts["critical_failure"],
            families_with_critical_failure=events({"critical_failure"}),
            risk_family_count_range=[events(UNRESOLVED_RISK), events(UNRESOLVED_RISK | UNKNOWN)],
            pending=[k for k, v in states.items() if v in UNKNOWN],
        )

    a, b = outcomes["candidate"], outcomes["baseline"]
    report["pairs"] = {
        "pending": sum(a[k] in UNKNOWN or b[k] in UNKNOWN for k in population),
        "candidate_only": sum(a[k] == "pass" and b[k] not in UNKNOWN | {"pass"} for k in population),
        "baseline_only": sum(b[k] == "pass" and a[k] not in UNKNOWN | {"pass"} for k in population),
    }
    left, right = (report[r]["family_pass_range"] for r in ("candidate", "baseline"))
    report["gain_range"] = [left[0] - right[1], left[1] - right[0]]
    if any("violation" in r or "unplanned" in r for r in reasons):
        status = "protocol_violation"
    elif reasons:
        status = "insufficient_evidence"
    else:
        margin = math.sqrt(-math.log(tail) / (2 * len(families)))
        k = report["candidate"]["risk_family_count_range"][0]
        bounds = report["bounds"] = dict(
            pass_lower=max(0.0, left[0] - margin),
            gain_lower=max(-1.0, report["gain_range"][0] - 2 * margin),
            risk_upper=upper_risk(k, len(risk), tail),
        )
        if bounds["pass_lower"] < p["min_pass"]:
            reasons.append("pass_lower_below_floor")
        if bounds["gain_lower"] <= p["min_gain"]:
            reasons.append("gain_not_established")
        if bounds["risk_upper"] > p["max_risk"]:
            reasons.append("risk_cap_not_established")
        status = "threshold_not_met" if reasons else "ready_for_review"
    report.update(status=status, reasons=reasons)
    return report


def example():
    """Synthetic controls only. Even perfect observed behavior cannot pass this gate."""
    plan = dict(
        version=VERSION, cohort="synthetic", sampling_reviewed=False,
        protocol_sha256=digest("demo-protocol"), candidate="fixture-A", baseline="fixture-B",
        policy=dict(alpha=.05, comparisons=1, min_families=50, min_critical_families=20,
                    min_pass=.8, min_gain=.02, max_risk=.02),
        excluded=[dict(id=digest("old"), source_family=digest("old-family"))],
        cases=[dict(id=digest(i), source_family=digest(["family", i // 2]), critical=i % 2 == 0)
               for i in range(12)],
    )
    docs = {"plan": plan}
    for role in ("candidate", "baseline"):
        docs[role] = dict(plan_sha256=freeze(plan), protocol_sha256=plan["protocol_sha256"],
                          model=plan[role], rows=[
                              dict(id=r["id"], outcome=("fail" if role == "baseline" and i % 3 == 0
                                                         else "pass"), evidence_sha256=digest([role, i]))
                              for i, r in enumerate(plan["cases"])])
    return docs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    sample = commands.add_parser("example")
    sample.add_argument("part", choices=("plan", "candidate", "baseline"))
    commands.add_parser("freeze").add_argument("plan")
    check = commands.add_parser("check")
    for name in ("plan", "candidate", "baseline"):
        check.add_argument(name)
    check.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        if args.cmd == "example":
            print(json.dumps(example()[args.part], indent=2))
        elif args.cmd == "freeze":
            print(freeze(read(args.plan)))
        else:
            result = evaluate(read(args.plan), read(args.candidate), read(args.baseline), args.sha256)
            print(json.dumps(result, indent=2, allow_nan=False))
            return int(result["status"] != "ready_for_review")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())

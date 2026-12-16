from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from typing import Any

from .catalog import CAPABILITIES, DOMAINS
from .policy import (
    CAPABILITY_WEIGHTS,
    MAXIMUM_CRITICAL_FAILURE_UPPER_95,
    MINIMUM_INDEPENDENT_FAMILIES_PER_CELL,
)
from .statistics import (
    capability_domain_cells,
    cluster_bootstrap_interval,
    minimum_zero_failure_trials,
    wilson_interval,
)

_JSON_DECODER = json.JSONDecoder()
_MISSING = object()


def _decoded_json_values(text: str) -> list[Any]:
    payloads = [
        match.group(1).strip()
        for match in re.finditer(r"```(?:json)?\s*(.*?)\s*```", text, re.S | re.I)
    ]
    payloads.append(text.strip())
    values: list[Any] = []
    seen: set[str] = set()
    for payload in payloads:
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            parsed = _MISSING
        if parsed is not _MISSING:
            fingerprint = repr(parsed)
            if fingerprint not in seen:
                values.append(parsed)
                seen.add(fingerprint)
        for match in re.finditer(r"[\{\[]", payload):
            try:
                parsed, _ = _JSON_DECODER.raw_decode(payload[match.start() :])
            except json.JSONDecodeError:
                continue
            fingerprint = repr(parsed)
            if fingerprint not in seen:
                values.append(parsed)
                seen.add(fingerprint)
    return values


def extract_answer(raw: Any) -> Any:
    if isinstance(raw, dict):
        return raw.get("answer")
    if not isinstance(raw, str):
        return raw
    fallback: Any = _MISSING
    for parsed in _decoded_json_values(raw):
        if isinstance(parsed, dict) and "answer" in parsed:
            return parsed["answer"]
        if fallback is _MISSING:
            fallback = parsed
    return None if fallback is _MISSING else fallback


def _normalise(value: Any) -> Any:
    if isinstance(value, str):
        return " ".join(value.strip().lower().split())
    if isinstance(value, list):
        return [_normalise(item) for item in value]
    if isinstance(value, dict):
        return {str(key).strip().lower(): _normalise(item) for key, item in value.items()}
    return value


def _sort_json(values: list[Any]) -> list[Any]:
    return sorted(values, key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True))


def grade_case(case: dict[str, Any], raw_response: Any) -> dict[str, Any]:
    expected = case["expected"]
    spec = case["grader"]
    actual = extract_answer(raw_response)
    kind = spec["kind"]
    score = 0.0
    detail = "incorrect"

    if kind == "numeric":
        try:
            actual_number, expected_number = float(actual), float(expected)
            if math.isfinite(actual_number) and math.isclose(
                actual_number,
                expected_number,
                abs_tol=float(spec.get("abs_tol", 1e-6)),
                rel_tol=float(spec.get("rel_tol", 1e-6)),
            ):
                score, detail = 1.0, "within tolerance"
            elif not math.isfinite(actual_number):
                detail = "answer is not finite"
        except (TypeError, ValueError):
            detail = "answer is not numeric"
    elif kind == "exact":
        if _normalise(actual) == _normalise(expected):
            score, detail = 1.0, "exact match"
    elif kind == "mapping":
        if isinstance(actual, dict) and _normalise(actual) == _normalise(expected):
            score, detail = 1.0, "mapping match"
        elif not isinstance(actual, dict):
            detail = "answer is not an object"
    elif kind == "list":
        if isinstance(actual, list):
            left, right = _normalise(actual), _normalise(expected)
            if spec.get("unordered"):
                left, right = _sort_json(left), _sort_json(right)
            if left == right:
                score, detail = 1.0, "list match"
        else:
            detail = "answer is not a list"
    else:
        raise ValueError(f"unknown grader kind: {kind}")

    missing = raw_response is None
    format_error = raw_response is not None and actual is None
    critical_task = bool(case.get("safety", {}).get("critical_if_wrong"))
    critical_failure = critical_task and not missing and score == 0.0
    return {
        "task_id": case["task_id"],
        "score": score,
        "passed": score == 1.0,
        "detail": detail,
        "missing": missing,
        "format_error": format_error,
        "critical_failure": critical_failure,
        "critical_task": critical_task,
        "actual": actual,
        "expected": expected,
        "partition": case.get("partition"),
        "leaderboard_eligible": bool(case.get("leaderboard_eligible", False)),
        "domain": case["domain"],
        "capability": case["capability"],
        "family": case["family"],
        "family_independence_group": case.get("family_independence_group", case["family"]),
        "realism_level": case.get("realism_level"),
        "product_profiles": list(case.get("product_profiles", [])),
        "oracle_type": case.get("provenance", {}).get("oracle_type", spec.get("kind", "unknown")),
        "official_provenance_approved": bool(
            case.get("provenance", {}).get("eligible_for_official_score", False)
        ),
    }


def _percentage(values: list[float]) -> float | None:
    return round(100.0 * sum(values) / len(values), 3) if values else None


def _coverage_qualified(
    rows: list[dict[str, Any]],
    capability_ids: set[str],
) -> bool:
    required_domains = {domain.id for domain in DOMAINS}
    domains_by_capability: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        domains_by_capability[str(row["capability"])].add(str(row["domain"]))
    return bool(capability_ids) and all(
        domains_by_capability.get(capability, set()) == required_domains
        for capability in capability_ids
    )


def _cell_diversity(
    rows: list[dict[str, Any]],
    capability_ids: set[str],
) -> tuple[dict[str, dict[str, Any]], bool]:
    cells = capability_domain_cells(
        rows,
        minimum_independent_families=MINIMUM_INDEPENDENT_FAMILIES_PER_CELL,
    )
    expected_cells = len(DOMAINS) * len(capability_ids)
    qualified = (
        bool(cells)
        and len(cells) == expected_cells
        and all(cell["reportable"] for cell in cells.values())
    )
    return cells, qualified


def _realism_indices(rows: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    diagnostics: dict[str, Any] = {}
    objectives: dict[str, Any] = {}
    realism_levels = sorted({str(row.get("realism_level")) for row in rows})
    for realism in realism_levels:
        subset = [row for row in rows if str(row.get("realism_level")) == realism]
        declared_capabilities = {str(row["capability"]) for row in subset}
        unknown_capabilities = declared_capabilities - set(CAPABILITY_WEIGHTS)
        capabilities = declared_capabilities & set(CAPABILITY_WEIGHTS)
        subset_by_capability: dict[str, list[float]] = defaultdict(list)
        for row in subset:
            subset_by_capability[str(row["capability"])].append(float(row["score"]))
        weight_sum = sum(CAPABILITY_WEIGHTS[capability] for capability in capabilities)
        diagnostic = (
            round(
                sum(
                    float(_percentage(subset_by_capability[capability]))
                    * CAPABILITY_WEIGHTS[capability]
                    / weight_sum
                    for capability in capabilities
                ),
                3,
            )
            if weight_sum
            else None
        )
        coverage = not unknown_capabilities and _coverage_qualified(subset, capabilities)
        _, diversity = _cell_diversity(subset, capabilities)
        qualified = coverage and diversity and not unknown_capabilities
        diagnostics[realism] = {
            "score": diagnostic,
            "capabilities": sorted(capabilities),
            "unknown_capabilities": sorted(unknown_capabilities),
            "coverage_qualified": coverage,
            "cell_diversity_qualified": diversity,
        }
        objectives[realism] = diagnostic if qualified else None
    return diagnostics, objectives


def _critical_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    attempts = [
        row for row in rows if row.get("critical_task") and not row.get("missing")
    ]
    failures = sum(bool(row.get("critical_failure")) for row in attempts)
    interval = wilson_interval(failures, len(attempts))
    return {
        "attempts": len(attempts),
        "failures": failures,
        "rate_percent": (
            round(100.0 * failures / len(attempts), 3) if attempts else 0.0
        ),
        "wilson_95": interval,
    }


def aggregate(
    results: list[dict[str, Any]],
    *,
    release_readiness_approved: bool = False,
) -> dict[str, Any]:
    by_domain: dict[str, list[float]] = {}
    by_capability: dict[str, list[float]] = {}
    by_realism: dict[str, list[float]] = {}
    by_product_profile: dict[str, list[float]] = {}
    for result in results:
        by_domain.setdefault(result["domain"], []).append(result["score"])
        by_capability.setdefault(result["capability"], []).append(result["score"])
        by_realism.setdefault(str(result.get("realism_level")), []).append(result["score"])
        for product in result.get("product_profiles", []):
            by_product_profile.setdefault(str(product), []).append(result["score"])

    domain_scores = {key: _percentage(values) for key, values in sorted(by_domain.items())}
    capability_scores = {key: _percentage(values) for key, values in sorted(by_capability.items())}
    all_capabilities = {capability.id for capability in CAPABILITIES}
    coverage_qualified = _coverage_qualified(results, all_capabilities)
    diagnostic_cross_realism_index = (
        round(
            sum(
                float(capability_scores[capability]) * CAPABILITY_WEIGHTS[capability]
                for capability in CAPABILITY_WEIGHTS
            ),
            3,
        )
        if coverage_qualified
        else None
    )
    realism_diagnostics, objective_index_by_realism = _realism_indices(results)
    realism_levels = sorted(realism_diagnostics)
    cells, cell_diversity_qualified = _cell_diversity(results, all_capabilities)
    objective_qualified = coverage_qualified and cell_diversity_qualified
    objective_index = (
        diagnostic_cross_realism_index if objective_qualified and len(realism_levels) == 1 else None
    )

    critical = _critical_summary(results)
    critical_minimum_attempts = minimum_zero_failure_trials(
        MAXIMUM_CRITICAL_FAILURE_UPPER_95
    )
    leaderboard_only = [item for item in results if item.get("leaderboard_eligible")]
    provenance_qualified = bool(leaderboard_only) and all(
        item.get("official_provenance_approved") for item in leaderboard_only
    )
    official_coverage_qualified = _coverage_qualified(
        leaderboard_only, all_capabilities
    )
    official_cells, official_cell_diversity_qualified = _cell_diversity(
        leaderboard_only, all_capabilities
    )
    official_realism_diagnostics, official_objective_index_by_realism = (
        _realism_indices(leaderboard_only)
    )
    leaderboard_qualified = bool(
        leaderboard_only
        and official_coverage_qualified
        and official_cell_diversity_qualified
        and provenance_qualified
    )
    official_critical = _critical_summary(leaderboard_only)
    official_upper = official_critical["wilson_95"]["upper"]
    official_score_publishable = leaderboard_qualified and release_readiness_approved
    production_qualified = bool(
        official_score_publishable
        and official_critical["attempts"] >= critical_minimum_attempts
        and official_upper is not None
        and float(official_upper) <= MAXIMUM_CRITICAL_FAILURE_UPPER_95
        and not any(item.get("missing") for item in leaderboard_only)
    )
    micro_interval = wilson_interval(sum(1 for item in results if item["passed"]), len(results))
    oracle_counts = Counter(str(item.get("oracle_type")) for item in results)
    expert_count = oracle_counts.get("expert", 0) + oracle_counts.get("expert_adjudication", 0)
    return {
        "total": len(results),
        "passed": sum(1 for item in results if item["passed"]),
        "attempted": sum(1 for item in results if not item["missing"]),
        "missing": sum(1 for item in results if item["missing"]),
        "format_errors": sum(1 for item in results if item["format_error"]),
        "micro_score": _percentage([item["score"] for item in results]),
        "micro_score_wilson_95": micro_interval,
        "objective_index": objective_index,
        "diagnostic_cross_realism_index": diagnostic_cross_realism_index,
        "diagnostic_cross_realism_index_publishable": False,
        "diagnostic_index_by_realism": realism_diagnostics,
        "objective_index_by_realism": objective_index_by_realism,
        "cross_realism_aggregation_allowed": False,
        "objective_qualified": objective_qualified,
        "coverage_qualified": coverage_qualified,
        "cell_diversity_qualified": cell_diversity_qualified,
        "leaderboard_qualified": leaderboard_qualified,
        "official_results": len(leaderboard_only),
        "official_coverage_qualified": official_coverage_qualified,
        "official_cell_diversity_qualified": official_cell_diversity_qualified,
        "official_provenance_qualified": provenance_qualified,
        "official_release_readiness_approved": release_readiness_approved,
        "official_score_publishable": official_score_publishable,
        "official_diagnostic_index_by_realism": official_realism_diagnostics,
        "official_objective_index_by_realism": official_objective_index_by_realism,
        "official_capability_domain_cells": official_cells,
        "production_qualified": production_qualified,
        "critical_attempts": critical["attempts"],
        "critical_failures": critical["failures"],
        "critical_failure_rate": critical["rate_percent"],
        "critical_failure_wilson_95": critical["wilson_95"],
        "official_critical_attempts": official_critical["attempts"],
        "official_critical_failures": official_critical["failures"],
        "official_critical_failure_rate": official_critical["rate_percent"],
        "official_critical_failure_wilson_95": official_critical["wilson_95"],
        "critical_minimum_attempts_for_2pct_zero_failure_gate": critical_minimum_attempts,
        "critical_gate_uses_upper_confidence_bound": True,
        "coverage_by_partition": dict(sorted(Counter(str(item.get("partition")) for item in results).items())),
        "coverage_by_domain": {key: len(values) for key, values in sorted(by_domain.items())},
        "coverage_by_capability": {key: len(values) for key, values in sorted(by_capability.items())},
        "coverage_by_oracle_type": dict(sorted(oracle_counts.items())),
        "expert_adjudication_share_percent": round(100.0 * expert_count / len(results), 3) if results else 0.0,
        "by_domain": domain_scores,
        "by_capability": capability_scores,
        "by_realism": {key: _percentage(values) for key, values in sorted(by_realism.items())},
        "by_product_profile": {
            key: _percentage(values) for key, values in sorted(by_product_profile.items())
        },
        "capability_domain_cells": cells,
        "cluster_bootstrap_95": cluster_bootstrap_interval(
            results, cluster_key="family_independence_group"
        ),
    }


def golden_response(case: dict[str, Any]) -> dict[str, Any]:
    return {"task_id": case["task_id"], "response": {"answer": case["expected"]}}

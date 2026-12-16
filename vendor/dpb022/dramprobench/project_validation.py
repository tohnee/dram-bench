from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import __version__
from .policy import (
    CAPABILITY_WEIGHTS,
    MAXIMUM_CRITICAL_FAILURE_UPPER_95,
    MINIMUM_INDEPENDENT_FAMILIES_PER_CELL,
    validate_policy_invariants,
)
from .readiness import validate_taskpack_registry
from .statistics import minimum_zero_failure_trials


def _read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"required project file is missing: {path}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {path}: {exc.msg} at line {exc.lineno}") from None
    if not isinstance(value, dict):
        raise ValueError(f"project file must contain a JSON object: {path}")
    return value


def validate_scoring_config(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if config.get("benchmark_version") != __version__:
        errors.append(
            f"scoring benchmark_version {config.get('benchmark_version')!r} != {__version__!r}"
        )
    if config.get("source_of_truth") != "dramprobench.policy":
        errors.append("scoring source_of_truth must be 'dramprobench.policy'")
    weights = config.get("capability_weights")
    if weights != CAPABILITY_WEIGHTS:
        errors.append(
            f"scoring capability_weights drifted from code policy: {weights!r} != {CAPABILITY_WEIGHTS!r}"
        )
    aggregation = config.get("aggregation", {})
    if (
        aggregation.get("minimum_independent_families_per_domain_capability_cell")
        != MINIMUM_INDEPENDENT_FAMILIES_PER_CELL
    ):
        errors.append("scoring minimum independent-family count drifted from code policy")
    if aggregation.get("cross_realism_single_score_allowed") is not False:
        errors.append("cross-realism single-score publication must remain disabled")
    gate = config.get("production_gate", {})
    if gate.get("maximum_critical_failure_upper_95_percent") != (
        100.0 * MAXIMUM_CRITICAL_FAILURE_UPPER_95
    ):
        errors.append("critical-failure upper-bound threshold drifted from code policy")
    expected_trials = minimum_zero_failure_trials(MAXIMUM_CRITICAL_FAILURE_UPPER_95)
    if gate.get("minimum_zero_failure_critical_attempts") != expected_trials:
        errors.append(
            f"minimum zero-failure attempts must be {expected_trials}, "
            f"found {gate.get('minimum_zero_failure_critical_attempts')!r}"
        )
    return errors


def validate_project_files(project_root: Path) -> dict[str, Any]:
    root = project_root.resolve()
    errors = validate_policy_invariants()
    checked: list[str] = []
    try:
        scoring_path = root / "config" / "scoring.json"
        scoring = _read_object(scoring_path)
        checked.append(str(scoring_path.relative_to(root)))
        errors.extend(validate_scoring_config(scoring))

        taskpack_path = root / "tasks" / "external" / "taskpacks.json"
        taskpacks = _read_object(taskpack_path)
        checked.append(str(taskpack_path.relative_to(root)))
        errors.extend(validate_taskpack_registry(taskpacks))
    except ValueError as exc:
        errors.append(str(exc))
    return {
        "schema_version": "dramprobench-project-validation-v1",
        "benchmark_version": __version__,
        "project_root": str(root),
        "valid": not errors,
        "checked": checked,
        "errors": errors,
    }

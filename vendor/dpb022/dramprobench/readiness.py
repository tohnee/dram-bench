from __future__ import annotations

from collections import Counter
from typing import Any

from . import __version__
from .catalog import DOMAINS
from .firewall import validate_cases
from .policy import (
    CAPABILITY_WEIGHTS,
    FAMILY_VERIFIED_INDEPENDENT,
    MATURITY_LEVELS,
    MATURITY_ORDER,
    PARTITION_PUBLIC_DEV,
)


def _independent_oracle_count(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, list):
        return len({str(item) for item in value if str(item)})
    return 0


def validate_taskpack_registry(registry: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if registry.get("benchmark_version") != __version__:
        errors.append(
            f"taskpack benchmark_version {registry.get('benchmark_version')!r} "
            f"!= {__version__!r}"
        )
    configured_order = registry.get("policy", {}).get("maturity_order")
    if configured_order != list(MATURITY_LEVELS):
        errors.append(
            f"maturity_order must match code policy: "
            f"{configured_order!r} != {list(MATURITY_LEVELS)!r}"
        )
    seen: set[str] = set()
    packs = registry.get("taskpacks")
    if not isinstance(packs, list):
        return [*errors, "taskpacks must be an array"]
    for pack in packs:
        if not isinstance(pack, dict):
            errors.append("task pack entries must be objects")
            continue
        pack_id = str(pack.get("id", ""))
        if not pack_id:
            errors.append("task pack without id")
        elif pack_id in seen:
            errors.append(f"duplicate task pack id: {pack_id}")
        seen.add(pack_id)
        maturity = pack.get("maturity")
        if maturity not in MATURITY_ORDER:
            errors.append(f"{pack_id}: unknown maturity {maturity!r}")
        domains = pack.get("domains")
        if not isinstance(domains, list) or not domains:
            errors.append(f"{pack_id}: domains are required")
        else:
            invalid_domains = sorted(set(map(str, domains)) - {item.id for item in DOMAINS})
            if invalid_domains:
                errors.append(f"{pack_id}: unknown domains {invalid_domains}")
        capabilities = pack.get("capabilities")
        if not isinstance(capabilities, list) or not capabilities:
            errors.append(f"{pack_id}: capabilities are required")
        elif invalid := sorted(set(map(str, capabilities)) - set(CAPABILITY_WEIGHTS)):
            errors.append(f"{pack_id}: unknown capabilities {invalid}")
        realism_caps = pack.get("realism_caps")
        if not isinstance(realism_caps, dict) or not realism_caps:
            errors.append(f"{pack_id}: realism_caps are required")
        evidence = pack.get("evidence")
        if not isinstance(evidence, dict):
            errors.append(f"{pack_id}: evidence must be an object")
            evidence = {}
        if maturity in {"sealed-ready", "industrial-validated"}:
            digest = evidence.get("container_digest")
            if not isinstance(digest, str) or not digest.startswith("sha256:"):
                errors.append(f"{pack_id}: sha256 container_digest is required for {maturity}")
            controls = evidence.get("negative_controls")
            if not isinstance(controls, list) or not controls:
                errors.append(f"{pack_id}: negative_controls are required for {maturity}")
            if not evidence.get("leakage_review"):
                errors.append(f"{pack_id}: leakage_review is required for {maturity}")
            if _independent_oracle_count(evidence.get("independent_oracles")) < 2:
                errors.append(f"{pack_id}: at least two independent oracles are required")
            coverage_cells = pack.get("coverage_cells")
            if not isinstance(coverage_cells, list) or not coverage_cells:
                errors.append(f"{pack_id}: explicit coverage_cells are required for {maturity}")
            else:
                if len(coverage_cells) != len(set(map(str, coverage_cells))):
                    errors.append(f"{pack_id}: coverage_cells must be unique")
                allowed = {
                    f"{domain}:{capability}"
                    for domain in pack.get("domains", [])
                    for capability in pack.get("capabilities", [])
                }
                invalid_cells = sorted(
                    str(cell) for cell in coverage_cells if str(cell) not in allowed
                )
                if invalid_cells:
                    errors.append(
                        f"{pack_id}: coverage_cells fall outside declared domains/capabilities: "
                        f"{invalid_cells}"
                    )
    return errors


def attest_release_cases(
    plan: dict[str, Any],
    cases: list[Any],
    *,
    cases_sha256: str,
) -> dict[str, Any]:
    errors: list[str] = []
    valid_objects = [case for case in cases if isinstance(case, dict)]
    if len(valid_objects) != len(cases):
        errors.append(f"{len(cases) - len(valid_objects)} case entries are not objects")
    firewall_report = validate_cases(valid_objects)
    errors.extend(f"case firewall: {error}" for error in firewall_report["errors"])
    slots = {
        str(slot.get("slot_id")): slot
        for slot in plan.get("slots", [])
        if isinstance(slot, dict) and slot.get("slot_id")
    }
    observed: dict[str, dict[str, Any]] = {}
    for case in valid_objects:
        slot_id = case.get("release_slot_id")
        if not isinstance(slot_id, str) or not slot_id:
            errors.append(f"{case.get('task_id')}: missing release_slot_id")
            continue
        if slot_id in observed:
            errors.append(f"duplicate release_slot_id: {slot_id}")
            continue
        observed[slot_id] = case
        slot = slots.get(slot_id)
        if slot is None:
            errors.append(f"{case.get('task_id')}: unknown release_slot_id {slot_id}")
            continue
        for field in ("partition", "domain", "capability", "leaderboard_eligible"):
            if case.get(field) != slot.get(field):
                errors.append(
                    f"{case.get('task_id')}: {field} does not match release slot {slot_id}"
                )
    missing_slots = sorted(set(slots) - set(observed))
    if missing_slots:
        errors.append(f"{len(missing_slots)} release slots are absent from approved cases")
    return {
        "schema_version": "dramprobench-release-case-attestation-v1",
        "valid": not errors,
        "cases": len(cases),
        "release_slots_expected": len(slots),
        "release_slots_observed": len(observed),
        "cases_sha256": cases_sha256,
        "firewall_manifest_sha256": firewall_report["manifest_sha256"],
        "errors": errors,
        "warnings": firewall_report["warnings"],
    }


def release_readiness(
    plan: dict[str, Any],
    taskpacks: dict[str, Any],
    resources: dict[str, Any],
    *,
    approved_cases_attestation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .release_plan import validate_release_plan

    blockers: list[str] = []
    warnings: list[str] = []
    blockers.extend(validate_release_plan(plan))
    if (
        not isinstance(approved_cases_attestation, dict)
        or approved_cases_attestation.get("valid") is not True
    ):
        blockers.append("approved 320-case release manifest is absent or invalid")
    registry_errors = validate_taskpack_registry(taskpacks)
    blockers.extend(registry_errors)
    raw_packs = taskpacks.get("taskpacks", [])
    packs = (
        [pack for pack in raw_packs if isinstance(pack, dict)]
        if isinstance(raw_packs, list)
        else []
    )
    raw_slots = plan.get("slots", [])
    slots = (
        [slot for slot in raw_slots if isinstance(slot, dict)]
        if isinstance(raw_slots, list)
        else []
    )
    sealed_cells = {
        str(cell)
        for pack in packs
        if MATURITY_ORDER.get(str(pack.get("maturity")), -1) >= MATURITY_ORDER["sealed-ready"]
        for cell in pack.get("coverage_cells", [])
    }
    sealed_capabilities = {cell.split(":", 1)[1] for cell in sealed_cells if ":" in cell}
    required_cells = {
        f"{slot.get('domain')}:{slot.get('capability')}"
        for slot in slots
        if slot.get("partition") != PARTITION_PUBLIC_DEV
    }
    missing_cells = sorted(required_cells - sealed_cells)
    if missing_cells:
        blockers.append(
            f"{len(missing_cells)} scored domain-capability cells lack sealed-ready coverage"
        )
    required_capabilities = set(CAPABILITY_WEIGHTS)
    missing = sorted(required_capabilities - sealed_capabilities)
    if missing:
        blockers.append(f"no sealed-ready task pack coverage for capabilities: {missing}")
    if "E" not in sealed_capabilities:
        blockers.append("E carries 25% nominal weight but has no sealed-ready task pack")

    private_slots = [
        slot
        for slot in slots
        if slot.get("partition") != PARTITION_PUBLIC_DEV
    ]
    unverified_families = sum(
        slot.get("family_independence_status") != FAMILY_VERIFIED_INDEPENDENT
        for slot in private_slots
    )
    if unverified_families:
        blockers.append(f"{unverified_families} sealed/live slots lack verified independent-family attestations")
    if resources.get("expert_panel", {}).get("status") != "secured":
        blockers.append("expert author/reviewer panel is not secured")
    if resources.get("industrial_data_partners", {}).get("status") != "secured":
        warnings.append(
            "R3/R4 industrial tracks remain externally blocked; this does not block a public R0-R2 research pilot"
        )

    by_maturity = Counter(str(pack.get("maturity")) for pack in packs)
    return {
        "schema_version": "dramprobench-release-readiness-v1",
        "benchmark_version": __version__,
        "release_id": plan.get("release_id"),
        "approved_cases_attestation": approved_cases_attestation,
        "approved_cases_sha256": (
            approved_cases_attestation.get("cases_sha256")
            if isinstance(approved_cases_attestation, dict)
            and approved_cases_attestation.get("valid") is True
            else None
        ),
        "status": "blocked" if blockers else "ready",
        "official_leaderboard_publishable": not blockers,
        "production_certification_publishable": not blockers
        and resources.get("industrial_data_partners", {}).get("status") == "secured",
        "taskpacks_by_maturity": dict(sorted(by_maturity.items())),
        "required_domain_capability_cells": len(required_cells),
        "sealed_domain_capability_coverage": sorted(sealed_cells),
        "sealed_capability_coverage": sorted(sealed_capabilities),
        "blockers": blockers,
        "warnings": warnings,
    }

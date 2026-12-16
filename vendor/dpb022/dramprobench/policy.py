from __future__ import annotations


CAPABILITY_WEIGHTS: dict[str, float] = {
    "K": 0.10,
    "G": 0.15,
    "Q": 0.15,
    "D": 0.20,
    "E": 0.25,
    "X": 0.15,
}

MATURITY_LEVELS: tuple[str, ...] = (
    "idea",
    "contract-ready",
    "public-proxy",
    "sealed-ready",
    "industrial-validated",
)
MATURITY_ORDER = {name: index for index, name in enumerate(MATURITY_LEVELS)}

PARTITION_PUBLIC_DEV = "public_dev"
FAMILY_PUBLIC_SINGLE_TEMPLATE = "public-single-template-disclosed"
FAMILY_UNVERIFIED_PROVIDER = "unverified-provider-placeholder"
FAMILY_VERIFIED_INDEPENDENT = "verified-independent"

MINIMUM_INDEPENDENT_FAMILIES_PER_CELL = 3
MAXIMUM_CRITICAL_FAILURE_UPPER_95 = 0.02


def validate_policy_invariants() -> list[str]:
    errors: list[str] = []
    if set(CAPABILITY_WEIGHTS) != {"K", "G", "Q", "D", "E", "X"}:
        errors.append("capability weight ids must be exactly K/G/Q/D/E/X")
    if abs(sum(CAPABILITY_WEIGHTS.values()) - 1.0) > 1e-12:
        errors.append("capability weights must sum to 1.0")
    if len(MATURITY_LEVELS) != len(set(MATURITY_LEVELS)):
        errors.append("maturity levels must be unique")
    if MATURITY_LEVELS[-2:] != ("sealed-ready", "industrial-validated"):
        errors.append("sealed-ready and industrial-validated must be the final maturity levels")
    return errors

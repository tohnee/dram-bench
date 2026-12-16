from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from typing import Any, Iterable

from .policy import FAMILY_VERIFIED_INDEPENDENT, PARTITION_PUBLIC_DEV


FORBIDDEN_PROMPT_EXPORT_KEYS = {
    "expected",
    "grader",
    "gold",
    "golden",
    "reference_answer",
    "hidden_tests",
    "private_seed",
    "source_content",
}


def _canonical_text(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9_]+", text.lower()))


def _fingerprint(text: str) -> str:
    return hashlib.sha256(_canonical_text(text).encode()).hexdigest()


def _ngrams(text: str, n: int = 5) -> set[tuple[str, ...]]:
    tokens = _canonical_text(text).split()
    return {tuple(tokens[index : index + n]) for index in range(max(0, len(tokens) - n + 1))}


def _jaccard(left: set[Any], right: set[Any]) -> float:
    if not left and not right:
        return 1.0
    return len(left & right) / max(1, len(left | right))


def validate_prompt_exports(rows: Iterable[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        bad = sorted(FORBIDDEN_PROMPT_EXPORT_KEYS & set(row))
        if bad:
            errors.append(f"row {index} contains forbidden keys: {bad}")
        task_id = str(row.get("task_id", ""))
        if not task_id:
            errors.append(f"row {index} has no task_id")
        elif task_id in seen:
            errors.append(f"duplicate task_id: {task_id}")
        seen.add(task_id)
        if "prompt" not in row:
            errors.append(f"row {index} has no prompt")
    return errors


def validate_cases(cases: Iterable[dict[str, Any]], semantic_threshold: float = 0.92) -> dict[str, Any]:
    case_list = list(cases)
    errors: list[str] = []
    warnings: list[str] = []
    ids: set[str] = set()
    nonces: set[str] = set()
    lineage_partitions: dict[str, set[str]] = defaultdict(set)
    family_group_partitions: dict[str, set[str]] = defaultdict(set)
    fingerprint_partitions: dict[str, set[str]] = defaultdict(set)
    partition_prompts: dict[str, list[tuple[str, set[tuple[str, ...]]]]] = defaultdict(list)

    for index, case in enumerate(case_list):
        task_id = str(case.get("task_id", ""))
        if not task_id:
            errors.append(f"case {index}: missing task_id")
        elif task_id in ids:
            errors.append(f"duplicate task_id: {task_id}")
        ids.add(task_id)
        partition = str(case.get("partition", ""))
        lineage = str(case.get("source_lineage", ""))
        if not lineage:
            errors.append(f"{task_id}: missing source_lineage")
        lineage_partitions[lineage].add(partition)
        provenance = case.get("provenance", {})
        if provenance.get("target_model_output_used_as_gold") is not False:
            errors.append(f"{task_id}: gold provenance does not prohibit target-model output")
        if provenance.get("gold_authoring", {}).get("target_model_output_used") is not False:
            errors.append(f"{task_id}: gold_authoring must explicitly exclude target-model output")
        if provenance.get("multi_model_elicitation_performed") not in {True, False}:
            errors.append(f"{task_id}: multi_model_elicitation_performed must be explicit")
        family_group = str(case.get("family_independence_group", ""))
        if not family_group:
            errors.append(f"{task_id}: missing family_independence_group")
        family_group_partitions[family_group].add(partition)
        if case.get("leaderboard_eligible"):
            if not case.get("release_slot_id"):
                errors.append(f"{task_id}: leaderboard task is not bound to a release_slot_id")
            if provenance.get("eligible_for_official_score") is not True:
                errors.append(f"{task_id}: leaderboard task lacks official-score provenance approval")
            if provenance.get("direct_model_output_used_in_prompt") is not False:
                errors.append(f"{task_id}: leaderboard prompt cannot contain direct model-authored output")
            if case.get("family_independence_status") != FAMILY_VERIFIED_INDEPENDENT:
                errors.append(f"{task_id}: leaderboard task family independence is not verified")
            if provenance.get("gold_authoring", {}).get("independent_oracle_count", 0) < 2:
                errors.append(f"{task_id}: leaderboard task requires at least two independent oracle checks")
        if partition == PARTITION_PUBLIC_DEV and case.get("leaderboard_eligible"):
            errors.append(f"{task_id}: public dev task cannot be leaderboard eligible")
        if partition == PARTITION_PUBLIC_DEV and case.get("safety", {}).get(
            "contains_restricted_source"
        ):
            errors.append(f"{task_id}: restricted source in public partition")
        nonce = str(case.get("safety", {}).get("canary", ""))
        if not nonce:
            errors.append(f"{task_id}: missing canary")
        elif nonce in nonces:
            errors.append(f"duplicate canary: {nonce}")
        nonces.add(nonce)
        prompt = str(case.get("prompt", ""))
        fingerprint_partitions[_fingerprint(prompt)].add(partition)
        partition_prompts[partition].append((task_id, _ngrams(prompt)))

    for lineage, partitions in lineage_partitions.items():
        if len(partitions) > 1:
            errors.append(f"source lineage crosses partitions: {lineage} -> {sorted(partitions)}")
    for family_group, partitions in family_group_partitions.items():
        if len(partitions) > 1:
            errors.append(f"family independence group crosses partitions: {family_group} -> {sorted(partitions)}")
    for fingerprint, partitions in fingerprint_partitions.items():
        if len(partitions) > 1:
            errors.append(f"exact prompt fingerprint crosses partitions: {fingerprint[:12]}")

    partitions = sorted(partition_prompts)
    for left_index, left_partition in enumerate(partitions):
        for right_partition in partitions[left_index + 1 :]:
            for left_id, left_grams in partition_prompts[left_partition]:
                for right_id, right_grams in partition_prompts[right_partition]:
                    similarity = _jaccard(left_grams, right_grams)
                    if similarity >= semantic_threshold:
                        warnings.append(
                            f"high cross-partition 5-gram similarity {similarity:.3f}: {left_id} vs {right_id}"
                        )
    return {
        "valid": not errors,
        "cases": len(case_list),
        "errors": errors,
        "warnings": warnings,
        "manifest_sha256": hashlib.sha256(
            json.dumps(case_list, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
    }

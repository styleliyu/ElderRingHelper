"""Evidence-contract validation and offline audit for frozen P2 results."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from elden_rag.storage.repository import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]
_BUILD_ID = "p1-4529453fc01e697b"
_CHUNK_EVIDENCE_TYPES = {
    "item_description": "description",
    "dialogue": "npc_dialogue",
    "world_text": "world_text",
    "cutscene": "world_text",
    "tutorial": "world_text",
    "loading_text": "world_text",
    "location": "location",
    "character_profile": "entity_name",
}


class P2EvidenceAuditError(ValueError):
    """Raised when saved P2 evidence cannot be audited safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise P2EvidenceAuditError(f"cannot fingerprint P2 audit input {path}: {exc}") from exc
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P2EvidenceAuditError(f"invalid P2 audit JSON input {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise P2EvidenceAuditError(f"P2 audit JSON input must be an object: {path}")
    return value


def _load_jsonl(path: Path) -> tuple[dict[str, Any], ...]:
    records: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise P2EvidenceAuditError(f"invalid P2 audit JSONL input {path}: {exc}") from exc
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise P2EvidenceAuditError(f"invalid JSON at {path}:{line_number}: {exc}") from exc
        if not isinstance(value, dict):
            raise P2EvidenceAuditError(f"P2 audit row must be an object at {path}:{line_number}")
        records.append(value)
    return tuple(records)


def _display(path: Path, *, project_root: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _write_json_immutable(path: Path, value: Mapping[str, Any]) -> None:
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_text(encoding="utf-8") == payload:
            return
        raise P2EvidenceAuditError(f"refusing to overwrite immutable P2 audit: {path}")
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def evidence_contract_type(raw: Mapping[str, Any]) -> str | None:
    """Map one repository evidence row to the P2 golden-set vocabulary."""

    raw_type = str(raw.get("evidence_type") or "")
    if raw_type == "chunk":
        return _CHUNK_EVIDENCE_TYPES.get(str(raw.get("content_type") or ""))
    if raw_type == "relation":
        return "relationship"
    if raw_type == "fact" and raw.get("fact_type") == "theme_tag":
        return "theme_tag"
    if raw_type in {"acquisition", "stat"}:
        return raw_type
    return None


def _has_source(raw: Mapping[str, Any]) -> bool:
    return bool(raw.get("sources") or raw.get("source_refs") or raw.get("source_ref"))


def _supports_entity(raw: Mapping[str, Any], entity_id: str) -> bool:
    raw_type = str(raw.get("evidence_type") or "")
    if raw_type == "chunk":
        return entity_id in {str(value) for value in raw.get("entity_ids") or ()}
    if raw_type == "relation":
        return entity_id in {
            str(raw.get("source_entity_id") or ""),
            str(raw.get("target_entity_id") or ""),
        }
    return str(raw.get("entity_id") or "") == entity_id


def evaluate_evidence_contract(
    repository: Any,
    record: Mapping[str, Any],
    ranked_ids: Sequence[str],
    evidence_by_entity: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    """Evaluate the declared evidence contract without running retrieval."""

    requirements = record.get("evidence_requirements") or {}
    minimum = int(requirements.get("minimum_evidence_count") or 0)
    source_required = bool(requirements.get("source_required"))
    allowed_types = {str(value) for value in requirements.get("evidence_types") or ()}
    required_entities = tuple(str(value) for value in record.get("required_entity_ids") or ())
    required_relationships = {
        str(value) for value in requirements.get("required_relationship_ids") or ()
    }
    relationship_mode = str(requirements.get("relationship_mode") or "none")
    ranked = set(str(value) for value in ranked_ids)
    observed_relationships: set[str] = set()
    invalid_evidence_ids: set[str] = set()
    entity_results: dict[str, dict[str, Any]] = {}

    for entity_id in required_entities:
        qualifying: list[str] = []
        observed_types: set[str] = set()
        source_missing: list[str] = []
        unsupported: list[str] = []
        seen: set[str] = set()
        for raw_id in evidence_by_entity.get(entity_id, ()):
            evidence_id = str(raw_id)
            if evidence_id in seen:
                continue
            seen.add(evidence_id)
            raw = repository.get_evidence(evidence_id)
            if not isinstance(raw, Mapping):
                invalid_evidence_ids.add(evidence_id)
                continue
            contract_type = evidence_contract_type(raw)
            if contract_type is not None:
                observed_types.add(contract_type)
            if raw.get("evidence_type") == "relation":
                relation_id = str(raw.get("relationship_id") or evidence_id)
                certainty = str(raw.get("certainty") or "")
                if relationship_mode != "confirmed_only" or certainty == "confirmed":
                    observed_relationships.add(relation_id)
            has_source = _has_source(raw)
            if source_required and not has_source:
                source_missing.append(evidence_id)
            supports_entity = _supports_entity(raw, entity_id)
            if not supports_entity:
                unsupported.append(evidence_id)
            if (
                contract_type in allowed_types
                and (has_source or not source_required)
                and supports_entity
            ):
                qualifying.append(evidence_id)
        retrieved = entity_id in ranked
        entity_results[entity_id] = {
            "retrieved": retrieved,
            "required_types": sorted(allowed_types),
            "observed_types": sorted(observed_types),
            "qualifying_evidence_ids": qualifying,
            "qualifying_evidence_count": len(qualifying),
            "minimum_evidence_count": minimum,
            "source_missing_evidence_ids": sorted(source_missing),
            "unsupported_evidence_ids": sorted(unsupported),
            "passed": retrieved and len(qualifying) >= minimum,
        }

    missing_relationships = sorted(required_relationships - observed_relationships)
    entity_contract_passed = all(value["passed"] for value in entity_results.values())
    no_entity_contract = not required_entities and minimum == 0 and not allowed_types
    passed = (
        (entity_contract_passed if required_entities else no_entity_contract)
        and not missing_relationships
        and not invalid_evidence_ids
    )
    return {
        "passed": passed,
        "required_entity_count": len(required_entities),
        "passed_entity_count": sum(bool(value["passed"]) for value in entity_results.values()),
        "source_required": source_required,
        "relationship_mode": relationship_mode,
        "required_relationship_ids": sorted(required_relationships),
        "observed_relationship_ids": sorted(observed_relationships),
        "missing_required_relationship_ids": missing_relationships,
        "invalid_evidence_ids": sorted(invalid_evidence_ids),
        "entities": entity_results,
    }


def _audit_result(
    repository: Any,
    records: Mapping[str, Mapping[str, Any]],
    rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    per_query: list[dict[str, Any]] = []
    for row in rows:
        query_id = str(row.get("query_id") or "")
        if query_id not in records:
            raise P2EvidenceAuditError(f"saved report contains an unknown P2 query: {query_id}")
        record = records[query_id]
        evidence = row.get("evidence_ids") or {}
        if not isinstance(evidence, Mapping):
            raise P2EvidenceAuditError(f"saved evidence map is invalid for {query_id}")
        contract = evaluate_evidence_contract(
            repository,
            record,
            tuple(str(value) for value in row.get("ranked_entity_ids") or ()),
            evidence,
        )
        per_query.append({"query_id": query_id, **contract})
    applicable = [row for row in per_query if row["required_entity_count"] > 0]
    failed = [row["query_id"] for row in applicable if not row["passed"]]
    return {
        "query_count": len(per_query),
        "applicable_query_count": len(applicable),
        "passed_query_count": len(applicable) - len(failed),
        "failed_query_count": len(failed),
        "compliance_rate": (
            (len(applicable) - len(failed)) / len(applicable) if applicable else None
        ),
        "failed_query_ids": failed,
        "per_query": per_query,
    }


def audit_p2_evidence(
    *,
    project_root: Path | str = _ROOT,
    output_root: Path | str = "artifacts/rag",
    acceptance_report_path: Path | str | None = None,
    suite_path: Path | str | None = None,
    report_path: Path | str | None = None,
) -> dict[str, Any]:
    """Audit saved P2 acceptance rows against frozen SQLite; never rerun queries."""

    project_root = Path(project_root).resolve()
    output_root = Path(output_root)
    if not output_root.is_absolute():
        output_root = project_root / output_root
    build_root = output_root.resolve() / _BUILD_ID
    source_path = Path(
        acceptance_report_path or build_root / "reports" / "p2-hybrid.json"
    ).resolve()
    suite = Path(suite_path or project_root / "evals" / "p2" / "acceptance.jsonl").resolve()
    destination = Path(
        report_path or build_root / "reports" / "p2-evidence-audit-v2.json"
    ).resolve()
    build_manifest_path = build_root / "build-manifest.json"
    source = _load_json(source_path)
    if source.get("task") != "P2-T4" or source.get("split") != "acceptance":
        raise P2EvidenceAuditError("offline P2 audit requires the saved acceptance report")
    records_list = _load_jsonl(suite)
    records = {str(record.get("query_id") or ""): record for record in records_list}
    if len(records) != len(records_list):
        raise P2EvidenceAuditError("P2 acceptance suite contains duplicate query IDs")

    baseline = source.get("baseline_p1_on_p2_acceptance") or {}
    hybrid = source.get("hybrid_on_p2_acceptance") or {}
    baseline_rows = baseline.get("per_query") if isinstance(baseline, Mapping) else None
    hybrid_rows = hybrid.get("per_query") if isinstance(hybrid, Mapping) else None
    if not isinstance(baseline_rows, list) or not isinstance(hybrid_rows, list):
        raise P2EvidenceAuditError("saved P2 report has no baseline/Hybrid per-query rows")
    with ReadOnlyRepository.open_manifest(build_manifest_path) as repository:
        if repository.build_id != _BUILD_ID:
            raise P2EvidenceAuditError("P2 audit repository is not the frozen P1 build")
        baseline_audit = _audit_result(repository, records, baseline_rows)
        hybrid_audit = _audit_result(repository, records, hybrid_rows)

    baseline_passed = {
        row["query_id"] for row in baseline_audit["per_query"] if row["passed"]
    }
    hybrid_passed = {
        row["query_id"] for row in hybrid_audit["per_query"] if row["passed"]
    }
    regressions = sorted(baseline_passed - hybrid_passed)
    improvements = sorted(hybrid_passed - baseline_passed)
    source_gate = source.get("gate") or {}
    quality_gain = source_gate.get("quality_gain") if isinstance(source_gate, Mapping) else {}
    source_hybrid_metrics = hybrid.get("metrics") if isinstance(hybrid, Mapping) else {}
    source_hybrid_timing = hybrid.get("timing_ms") if isinstance(hybrid, Mapping) else {}
    timing_total = (
        source_hybrid_timing.get("hybrid_total")
        if isinstance(source_hybrid_timing, Mapping)
        else {}
    )
    macro_gain = float((quality_gain or {}).get("macro_mrr") or 0.0)
    recall_gain = float((quality_gain or {}).get("recall_at_20") or 0.0)
    p95_ms = float((timing_total or {}).get("p95_ms") or float("inf"))
    ranking_gain_passed = macro_gain >= 0.03 or recall_gain >= 0.03
    evidence_passed = not hybrid_audit["failed_query_ids"]
    status_passed = int((source_hybrid_metrics or {}).get("status_errors") or 0) == 0
    forbidden_passed = int((source_hybrid_metrics or {}).get("forbidden_hits") or 0) == 0
    boundary_passed = int((source_hybrid_metrics or {}).get("boundary_errors") or 0) == 0
    quality_passed = all(
        (ranking_gain_passed, evidence_passed, status_passed, forbidden_passed, boundary_passed)
    )
    latency_passed = p95_ms <= 138.42

    report: dict[str, Any] = {
        "schema_version": 1,
        "report_version": "p2-evidence-audit-v2",
        "task": "P2-T4-offline-evidence-audit",
        "status": "completed",
        "build_id": _BUILD_ID,
        "method": {
            "acceptance_rerun": False,
            "retrieval_or_model_execution": False,
            "source_per_query_rows_reused": True,
            "repository_read_only": True,
        },
        "inputs": {
            "acceptance_report": {
                "path": _display(source_path, project_root=project_root),
                "sha256": _sha256(source_path),
            },
            "acceptance_suite": {
                "path": _display(suite, project_root=project_root),
                "sha256": _sha256(suite),
                "records": len(records_list),
            },
            "build_manifest": {
                "path": _display(build_manifest_path, project_root=project_root),
                "sha256": _sha256(build_manifest_path),
            },
        },
        "baseline_p1": baseline_audit,
        "hybrid": hybrid_audit,
        "comparison": {
            "regressed_query_ids": regressions,
            "improved_query_ids": improvements,
            "no_evidence_contract_regressions": not regressions,
        },
        "quality_reassessment": {
            "ranking_gain_passed": ranking_gain_passed,
            "evidence_contract_passed": evidence_passed,
            "status_passed": status_passed,
            "forbidden_results_passed": forbidden_passed,
            "boundary_passed": boundary_passed,
            "quality_gate_passed": quality_passed,
            "latency_gate_passed": latency_passed,
            "overall_gate_passed": quality_passed and latency_passed,
            "macro_mrr_gain": macro_gain,
            "recall_at_20_gain": recall_gain,
            "hybrid_status_errors": int((source_hybrid_metrics or {}).get("status_errors") or 0),
            "hybrid_forbidden_hits": int((source_hybrid_metrics or {}).get("forbidden_hits") or 0),
            "hybrid_boundary_errors": int((source_hybrid_metrics or {}).get("boundary_errors") or 0),
            "hybrid_p95_ms": p95_ms,
        },
        "decision": {
            "formal_profile": "p1",
            "adopt_hybrid": False,
            "reason": (
                "Entity-ranking MRR improved, but the saved Hybrid rows do not satisfy "
                "the declared evidence, status, forbidden-result, boundary, and latency gates."
            ),
        },
    }
    _write_json_immutable(destination, report)
    return report


__all__ = [
    "P2EvidenceAuditError",
    "audit_p2_evidence",
    "evaluate_evidence_contract",
    "evidence_contract_type",
]

"""Search projection data helpers; no ranking, pagination or service lifecycle."""

from __future__ import annotations

from collections.abc import Callable, Mapping
import json
from typing import Any


def evidence_supports_entity(row: Mapping[str, Any], entity_id: str) -> bool:
    raw_type = str(row.get("evidence_type") or "")
    if raw_type == "chunk":
        return entity_id in {str(value) for value in row.get("entity_ids") or ()}
    if raw_type in {"relation", "relationship"}:
        return entity_id in {
            str(row.get("source_entity_id") or ""),
            str(row.get("target_entity_id") or ""),
        }
    return str(row.get("entity_id") or "") == entity_id


def structured_fact_for_evidence(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Project structured rows so answer Bundles cannot lose their facts."""

    payload = row.get("payload")
    if isinstance(payload, Mapping):
        return dict(payload)
    keys_by_type = {
        "fact": (
            "fact_id",
            "fact_type",
            "theme",
            "subtype",
            "relation",
            "basis",
            "evidence",
            "include_in_build",
        ),
        "acquisition": (
            "acquisition_id",
            "region",
            "location",
            "acquisition_type",
            "source_entity_id",
            "requirements",
            "prerequisites",
            "earliest_stage",
            "is_repeatable",
        ),
        "stat": (
            "stat_id",
            "game_version",
            "context",
            "damage_types",
            "requirements",
            "scaling",
            "weight",
            "fp_cost",
            "stamina_cost",
            "status_buildup",
            "upgrade_level",
            "affinity",
        ),
        "relation": (
            "relationship_id",
            "source_entity_id",
            "target_entity_id",
            "relationship_type",
            "relationship_category",
            "directionality",
            "confidence",
            "certainty",
            "assertion_type",
            "inference_note",
            "event_name",
            "evidence",
        ),
    }
    raw_type = str(row.get("evidence_type") or "")
    value = {
        key: row[key]
        for key in keys_by_type.get(raw_type, ())
        if row.get(key) is not None
    }
    return value or None


def quest_source_refs(candidate: Any) -> tuple[dict[str, Any], ...]:
    """Extract only path-free quest source labels from fused diagnostics."""

    values: list[Any] = []
    diagnostics = getattr(candidate, "diagnostics", {})
    channel_diagnostics = (
        diagnostics.get("channel_diagnostics", {})
        if isinstance(diagnostics, Mapping)
        else {}
    )
    if isinstance(channel_diagnostics, Mapping):
        structured = channel_diagnostics.get("structured", ())
        values.extend(structured if isinstance(structured, list) else [structured])
    if isinstance(diagnostics, Mapping) and diagnostics.get("quest_projection"):
        values.append(diagnostics)
    result: dict[str, dict[str, Any]] = {}
    for item in values:
        if not isinstance(item, Mapping) or not item.get("quest_projection"):
            continue
        for source_ref in item.get("quest_source_refs") or ():
            if not isinstance(source_ref, Mapping):
                continue
            source_id = str(source_ref.get("source_id") or "")
            if not source_id:
                continue
            safe_ref = {
                "source_id": source_id,
                "revision": str(source_ref.get("revision") or ""),
                "kind": str(source_ref.get("kind") or "fact"),
            }
            key = json.dumps(safe_ref, ensure_ascii=False, sort_keys=True)
            result[key] = safe_ref
    return tuple(result[key] for key in sorted(result))


def public_source_ref(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    if not isinstance(value, Mapping):
        return {}
    allowed = ("source_id", "url", "revision", "record_ids")
    return {key: value[key] for key in allowed if key in value and value[key] is not None}


def public_relation(
    relation: Mapping[str, Any],
    *,
    source_ref_projector: Callable[[Any], dict[str, Any]] = public_source_ref,
) -> dict[str, Any]:
    value = dict(relation)
    value["source_refs"] = [
        source_ref_projector(item) for item in relation.get("source_refs", [])
    ]
    value["evidence"] = [
        {
            key: item[key]
            for key in ("document_id", "source_record_ids", "source_url")
            if key in item and item[key] is not None
        }
        for item in relation.get("evidence", [])
        if isinstance(item, Mapping)
    ]
    return value


def public_detail_row(
    row: Mapping[str, Any],
    *,
    drop: tuple[str, ...] = (),
    source_ref_projector: Callable[[Any], dict[str, Any]] = public_source_ref,
) -> dict[str, Any]:
    """Remove local-only provenance fields from public detail payloads."""

    value = {
        key: item
        for key, item in row.items()
        if key != "build_id" and key not in drop
    }
    if "source_refs" in value:
        value["source_refs"] = [
            source_ref_projector(item)
            for item in value.get("source_refs", [])
            if isinstance(item, Mapping)
        ]
    return value


def projection_evidence_map(
    repository: Any,
    evidence_ids: tuple[str, ...],
    *,
    hydration: Any | None,
    reuse_hydrated_evidence: bool,
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Any]]:
    """Resolve projection rows, reusing only this request's hydration map."""

    requested = tuple(dict.fromkeys(str(value) for value in evidence_ids if str(value)))
    evidence_map: dict[str, Mapping[str, Any]] = {}
    reused_ids: set[str] = set()
    if hydration is not None and reuse_hydrated_evidence:
        hydrated_rows = getattr(hydration, "evidence_rows_by_id", {})
        if isinstance(hydrated_rows, Mapping):
            for evidence_id in requested:
                row = hydrated_rows.get(evidence_id)
                if isinstance(row, Mapping):
                    evidence_map[evidence_id] = row
                    reused_ids.add(evidence_id)

    repository_ids = tuple(value for value in requested if value not in reused_ids)
    repository_batch_calls = 0
    repository_single_calls = 0
    if repository_ids:
        get_many = getattr(repository, "get_evidence_many", None)
        if callable(get_many):
            loaded = get_many(repository_ids)
            repository_batch_calls = 1
            if isinstance(loaded, Mapping):
                evidence_map.update(
                    {
                        str(key): value
                        for key, value in loaded.items()
                        if isinstance(value, Mapping)
                    }
                )
        else:
            get_one = getattr(repository, "get_evidence", None)
            if callable(get_one):
                for evidence_id in repository_ids:
                    value = get_one(evidence_id)
                    repository_single_calls += 1
                    if isinstance(value, Mapping):
                        evidence_map[evidence_id] = value

    return evidence_map, {
        "requested_count": len(requested),
        "reused_count": len(reused_ids),
        "repository_read_count": len(repository_ids),
        "repository_batch_calls": repository_batch_calls,
        "repository_single_calls": repository_single_calls,
        "missing_count": sum(value not in evidence_map for value in requested),
        "reuse_enabled": bool(hydration is not None and reuse_hydrated_evidence),
    }

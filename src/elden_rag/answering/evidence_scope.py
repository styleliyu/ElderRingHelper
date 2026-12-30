"""Identify comparable facts and prevent one claim from mixing their scopes."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import json
from typing import Any

from elden_rag.domain.answer import Evidence, EvidenceBundle
from elden_rag.domain.equipment_evidence import CONFIGURATION_PREFIX, matches_detail_configuration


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


def chunk_evidence_type(content_type: object) -> str:
    return _CHUNK_EVIDENCE_TYPES.get(str(content_type), "chunk")


def _label(fact: Mapping[str, Any], *keys: str) -> str | None:
    return next((str(fact[k]) for k in keys if fact.get(k) is not None), None)


def _subject(item: Evidence) -> tuple[str, ...]:
    return tuple(sorted(set(item.entity_ids))) if item.entity_ids else (item.entity_id or "",)


def same_measurement(displayed: Any, observed: Any) -> bool:
    if isinstance(displayed, Mapping):
        return (
            isinstance(observed, Mapping) and displayed.keys() == observed.keys()
            and all(same_measurement(value, observed[key]) for key, value in displayed.items())
        )
    return type(displayed) is type(observed) and displayed == observed


def matches_stat_configuration(
    item: Evidence, entity_id: str | None, configurations: Sequence[Mapping[str, Any]],
) -> bool:
    """A filtered stat needs a matching row, never a guessed join to detail data."""
    fact = item.structured_fact or {}
    if item.evidence_id.startswith(CONFIGURATION_PREFIX):
        # Reconstruct the complete fingerprint only for possible matches. Multiple
        # rows can share these coordinates, so retain all of them for verification.
        candidates = [
            row for row in configurations
            if isinstance(row, Mapping) and row.get("entity_id") == item.entity_id
            and all(row.get(key) == fact.get(key) for key in ("context", "affinity", "upgrade_level"))
        ]
        return matches_detail_configuration(item, candidates)
    if not configurations or item.evidence_type != "stat":
        return True
    stat_id = fact.get("stat_id")
    if not stat_id or not item.entity_id:
        return False
    axes = ("form_id", "configuration_id", "context", "affinity", "upgrade_level", "game_version")
    return any(
        isinstance(row, Mapping)
        and not row.get("unknown") and row.get("stat_id") == stat_id
        and row.get("entity_id", entity_id) == item.entity_id
        and all(
            same_measurement(row[key], fact.get(key, item.game_version if key == "game_version" else None))
            for key in axes if key in row
        )
        and isinstance(values := row.get("values", {}), Mapping)
        and all(same_measurement(value, fact.get(key)) for key, value in values.items())
        for row in configurations
    )


def _field(fact: Mapping[str, Any]) -> str | None:
    return _label(fact, "conflict_group_id", "fact_key", "field", "stat_field", "property", "key", "attribute")


def _configuration(item: Evidence) -> tuple[str | None, ...] | None:
    fact = item.structured_fact or {}
    axes = (
        _label(fact, "form_id", "form"),
        _label(fact, "affinity"),
        _label(fact, "upgrade_level", "level"),
        _label(fact, "context"),
        _label(fact, "configuration_id"),
    )
    if any(axis is not None for axis in axes):
        return axes
    return (None,) if item.evidence_type == "stat" else None


def _route(item: Evidence) -> str | None:
    fact = item.structured_fact or {}
    return _label(fact, "route_id", "route", "acquisition_id")


def conflict_key(item: Evidence) -> tuple[Any, ...]:
    """A different route or upgrade is an alternative, not a conflicting report."""
    fact = item.structured_fact or {}
    return (
        _subject(item), item.build_id, item.game_version, item.data_version,
        _label(fact, "dataset_id"), _label(fact, "release"),
        item.evidence_type, _field(fact), _label(fact, "unit"), _configuration(item), _route(item),
    )


def repeated_stat_observation(items: Iterable[Evidence]) -> bool:
    """Provenance and all fields except the two row identifiers must match."""
    stat_ids = set()
    original = None
    for item in items:
        fact = item.structured_fact or {}
        stat_id = fact.get("stat_id")
        if (
            item.evidence_type != "stat" or fact.get("conflict_group_id") is not None
            or not isinstance(stat_id, str) or not stat_id.strip()
        ):
            return False
        numeric = ("value", "weight", "fp_cost", "stamina_cost")
        grouped = ("damage_types", "requirements", "scaling", "status_buildup")
        if not any(type(fact.get(key)) in (int, float) for key in numeric) and not any(
            isinstance(fact.get(key), (Mapping, list, tuple)) and fact[key] for key in grouped
        ):
            return False
        stat_ids.add(stat_id)
        # Compare the complete projection without changing the retained record.
        record = item.model_dump(mode="json")
        del record["evidence_id"], record["structured_fact"]["stat_id"]
        fingerprint = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if original is not None and fingerprint != original:
            return False
        original = fingerprint
    return len(stat_ids) > 1


def claim_scope_failures(items: Sequence[Evidence], bundle: EvidenceBundle) -> list[str]:
    """Source dataset labels describe references and need not equal a serving dataset."""
    versions: dict[str, set[str]] = {
        "build_id": {bundle.build_id}, "game_version": set(), "data_version": set(), "release": set(),
    }
    selected = bundle.diagnostics.get("dataset_id")
    datasets = {str(selected)} if selected else set()
    configurations = set()
    routes = set()
    equipment_owners: set[str] = set()
    route_owners: set[str] = set()
    units: dict[tuple[Any, ...], set[str]] = {}
    for item in items:
        fact = item.structured_fact or {}
        for axis, known in versions.items():
            for value in (getattr(item, axis, None), fact.get(axis)):
                if value is not None:
                    known.add(str(value))
        if fact.get("dataset_id") is not None:
            datasets.add(str(fact["dataset_id"]))
        subject = _subject(item)
        if item.evidence_type == "stat":
            equipment_owners.update(owner for owner in subject if owner)
        elif item.evidence_type == "acquisition":
            route_owners.update(owner for owner in subject if owner)
        config = _configuration(item)
        if config is not None:
            configurations.add((subject, config))
        route = _route(item)
        if route is not None or item.evidence_type == "acquisition":
            routes.add((subject, route or item.evidence_id))
        if fact.get("unit") is not None:
            units.setdefault((subject, _field(fact)), set()).add(str(fact["unit"]))
    errors = []
    if len(datasets) > 1:
        errors.append("mixed_evidence_dataset")
    if any(len(values) > 1 for values in versions.values()):
        errors.append("mixed_evidence_version")
    if len(configurations) > 1:
        errors.append("mixed_equipment_configuration")
    if len(routes) > 1:
        errors.append("mixed_acquisition_route")
    if equipment_owners and route_owners and equipment_owners.isdisjoint(route_owners):
        errors.append("mixed_condition_subject")
    if any(len(values) > 1 for values in units.values()):
        errors.append("mixed_fact_units")
    return errors

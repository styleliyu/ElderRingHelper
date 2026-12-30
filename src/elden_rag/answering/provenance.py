"""Verify source ownership and construct path-free, request-bound citation links."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from itertools import chain
import sqlite3
from typing import Any

from elden_rag.domain.search import EvidenceView, SearchResponse
from elden_rag.domain.answer import Evidence, EvidenceBundle, EvidenceSourceRef
from elden_rag.domain.equipment_evidence import CONFIGURATION_PREFIX
from elden_rag.retrieval.base import available_record, current_reader, current_record, normalize_query
from elden_rag.retrieval.name_terms import current_alias
from elden_rag.storage import RepositoryVersionError

from .evidence_scope import chunk_evidence_type, same_measurement


def _eligible_projection(item: EvidenceView, *, public_only: bool) -> bool:
    # Source DTOs intentionally omit administrative state. Check it before
    # converting a projected row, including before merging duplicate IDs.
    fact = item.structured_fact or {}
    if (not available_record(fact, public_only=public_only)
            or not all(available_record(ref, public_only=public_only) for ref in item.source_refs)):
        return False
    key = {"acquisition": "acquisition_id", "stat": "stat_id"}.get(item.evidence_type)
    if not key:
        return True
    return (fact.get(key, item.evidence_id) == item.evidence_id
            and fact.get("entity_id", item.entity_id) == item.entity_id
            and fact.get("member_id", item.entity_id) == item.entity_id)


def _exact_subject(response: SearchResponse, reader: Any) -> str | None:
    """Bind one strong name hit to current aliases, independently of weak suggestions."""
    if (response.status != "ok" or response.query_plan.get("intent") != "exact_entity"
            or response.request.get("allow_local_descriptions", True) is not True
            or reader is None or getattr(reader, "public_only", False)
            or not all(callable(getattr(reader, key, None)) for key in (
                "find_alias_matches", "get_evidence_many", "get_entities_many",
            ))):
        return None
    try:
        query = normalize_query(response.request.get("query", ""))
        if not query or not current_reader(reader) or reader.build_id != response.build_id:
            return None
        matches = reader.find_alias_matches(query, limit=10000)
        if not matches or len(matches) >= 10000:
            return None
        identities = set()
        names = set()
        for match in matches:
            owner = match["entity_id"]
            entity = match["entity"]
            if (not current_alias(reader, match) or entity.get("entity_id") != owner
                    or entity.get("build_id") != response.build_id
                    or normalize_query(match["alias"]) != query or match.get("match_kind", "exact") != "exact"):
                return None
            identities.add(("identity", entity["identity_id"]) if entity.get("identity_id") else ("entity", owner))
            if match.get("alias_type") in ("name_zh", "name_en", "alias"):
                names.add(owner)
        # Multiple forms can share one identity. A substring hit or a different
        # person with the same spelling cannot contribute evidence to this answer.
        if len(identities) != 1:
            return None
        hits = [row for group in response.groups for row in group.results if row.entity_id in names]
        if len(hits) != 1 or set(hits[0].hit_channels or hits[0].channels) != {"exact"}:
            return None
        return hits[0].entity_id if "fuzzy" not in hits[0].channels else None
    except (AttributeError, KeyError, TypeError, ValueError, RepositoryVersionError, OSError, sqlite3.Error):
        return None


def available_search_page(
    response: SearchResponse, *, public_only: bool, reader: Any = None,
) -> SearchResponse:
    """Drop unavailable projections without editing a shared search page."""
    suggestions = (response.query_plan.get("diagnostics") or {}).get("name_suggestions_only")
    # Search applies this policy to the weak bucket even when an exact hit
    # exists. Only a live local alias may disambiguate the main result.
    subject = _exact_subject(response, reader) if suggestions is True and not public_only else None
    rejected = set()
    for group in response.groups:
        for row in group.results:
            uncertain = set(row.hit_channels or row.channels) == {"fuzzy"}
            if suggestions:
                uncertain = uncertain or not subject or row.entity_id != subject
            members = {row.entity_id}
            members.update(v["entity_id"] for v in row.variants if isinstance(v.get("entity_id"), str))
            for item in row.evidence:
                if suggestions and (item.entity_id != subject or item.evidence_type != "chunk"
                                    or not item.chunk_id or item.strength != "direct"):
                    rejected.add(id(item))
                elif (uncertain or not _eligible_projection(item, public_only=public_only)
                        or item.chunk_id and item.entity_id not in members):
                    rejected.add(id(item))
    if not rejected and not suggestions:
        return response
    groups = [group.model_copy(update={"results": [
        row.model_copy(update={"evidence": [item for item in row.evidence if id(item) not in rejected]})
        for row in group.results
    ]}) for group in response.groups]
    return response.model_copy(update={"groups": groups, "weak_results": []})


def same_live_view(reader: Any, item: EvidenceView, record: Mapping[str, Any] | None, build: str) -> bool:
    owner = item.entity_id
    if (not owner or not record or not current_record(reader, record, owner) or record.get("build_id") != build
            or item.game_version is not None and item.game_version != record.get("game_version")
            or item.publicly_releasable and not record.get("publicly_releasable")
            or item.strength and item.strength != record.get("evidence_strength", "direct")):
        return False
    sources = record.get("source_refs") or record.get("sources") or ()
    if not item.source_refs or not all(
        any(all(same_measurement(value, raw.get(key)) for key, value in source.items()) for raw in sources)
        for source in item.source_refs
    ):
        return False
    if item.chunk_id:
        return (
            record.get("evidence_type") == "chunk" and item.chunk_id == record.get("chunk_id")
            and item.evidence_id in (record.get("evidence_id"), record.get("chunk_id"))
            and item.evidence_type in ("chunk", "text", chunk_evidence_type(record.get("content_type")))
            and item.text == record.get("text") and not item.structured_fact
            and item.evidence_kind in (None, record.get("evidence_kind", "original_text"))
            and owner in (record.get("entity_ids") or ())
        )
    key = {"stat": "stat_id", "fact": "fact_id", "acquisition": "acquisition_id"}.get(item.evidence_type)
    if (not key or record.get("evidence_type") != item.evidence_type or record.get(key) != item.evidence_id
            or record.get("entity_id") != owner or not item.structured_fact or item.text):
        return False
    payload = record.get("payload")
    if isinstance(payload, Mapping) and not current_record(reader, payload, owner):
        return False
    return any(isinstance(raw, Mapping) and all(
        k in raw and same_measurement(value, raw[k]) for k, value in item.structured_fact.items()
    ) for raw in (record, payload))


def live_owners(reader: Any, evidence: Iterable[Evidence]) -> bool:
    """Validate subjects, including both ends of a directed relation, in one read."""
    read = getattr(reader, "get_entities_many", None)
    if not callable(read):
        return True
    ids: dict[str, None] = {}
    for item in evidence:
        for owner in (item.entity_id,) if item.entity_id else item.entity_ids:
            ids[owner] = None
        if item.evidence_type in ("relation", "relationship"):
            fact = item.structured_fact or {}
            for endpoint in ("source_entity_id", "target_entity_id"):
                if owner := fact.get(endpoint):
                    ids[owner] = None
    if not ids:
        return True
    rows = read(tuple(ids))
    return isinstance(rows, Mapping) and all(current_record(reader, rows.get(owner), owner) for owner in ids)


def live_search_proof(
    response: SearchResponse, bundle: EvidenceBundle, reader: Any, service: Any, *, records_verified: bool = False,
) -> bool:
    """Recheck selected records once per reader. Do not run another search."""
    if reader is None or not bundle.evidence:
        return True
    try:
        if not current_reader(reader) or getattr(reader, "build_id", response.build_id) != response.build_id:
            return False
        configs = tuple(item for item in bundle.evidence
                        if item.evidence_type == "stat" and item.evidence_id.startswith(CONFIGURATION_PREFIX))
        if configs:
            check = getattr(service, "verified_configuration_evidence", None)
            if not callable(check) or not check(response, configs):
                return False
        keys = set(bundle.evidence_ids).difference(item.evidence_id for item in configs)
        read = getattr(reader, "get_evidence_many", None)
        if keys and not records_verified and callable(read):
            items = [item for group in response.groups for row in group.results
                     for item in row.evidence if item.evidence_id in keys]
            if keys != {item.evidence_id for item in items}:
                return False
            records = read(tuple(sorted(keys)))
            if not all(same_live_view(reader, item, records.get(item.evidence_id), response.build_id)
                       for item in items):
                return False
        return (live_owners(reader, bundle.evidence) and current_reader(reader)
                and getattr(reader, "build_id", response.build_id) == response.build_id)
    except (AttributeError, KeyError, TypeError, ValueError, RepositoryVersionError, OSError, sqlite3.Error):
        return False


def verify_search_scope(response: SearchResponse, dataset_id: str | None) -> None:
    """Check serving identifiers before either generation or local fallback."""
    def check(scope: Mapping[str, Any]) -> None:
        nonlocal dataset_id
        if scope.get("build_id") not in (None, response.build_id):
            raise ValueError("search evidence belongs to another build")
        if scope.get("dataset_id") is not None:
            if dataset_id is not None and scope["dataset_id"] != dataset_id:
                raise ValueError("search evidence belongs to another dataset")
            dataset_id = scope["dataset_id"]

    check(response.request)
    check(response.query_plan)
    diagnostics = response.query_plan.get("diagnostics")
    if isinstance(diagnostics, Mapping):
        check(diagnostics)
    matches = (result for group in response.groups for result in group.results)
    for result in chain(matches, response.weak_results):
        for item in result.evidence:
            fact = item.structured_fact
            if fact is None:
                continue
            check(fact)
            if item.game_version is not None and fact.get("game_version") not in (None, item.game_version):
                raise ValueError("search evidence has inconsistent game versions")


def _matches_reference(ref: EvidenceSourceRef, stored: Mapping[str, Any]) -> bool:
    record = EvidenceSourceRef.model_validate({
        name: stored[name] for name in EvidenceSourceRef.model_fields if name in stored
    })
    # Local path and filename may have already been removed at a public boundary.
    if ref.path is None or ref.file is None:
        record = record.model_copy(update={
            key: None for key in ("path", "file") if getattr(ref, key) is None
        })
    return ref == record


def verify_external_chunk(item: Evidence, row: Mapping[str, Any] | None, build_id: str) -> None:
    if (
        not row or not available_record(row) or row.get("build_id", build_id) != build_id
        or item.chunk_id != row["chunk_id"]
        or item.evidence_id not in {row["chunk_id"], row.get("evidence_id")}
        or item.text != row["text"] or item.structured_fact is not None
        or item.evidence_type not in {"text", "chunk", chunk_evidence_type(row.get("content_type"))}
        or item.evidence_kind != row.get("evidence_kind", "original_text")
        or item.strength != row.get("evidence_strength", "direct")
    ):
        raise ValueError("external evidence must match the selected source chunk; query for structured facts")
    if (
        item.build_id not in (None, build_id)
        or item.game_version not in (None, row.get("game_version"))
        or item.data_version not in (None, row.get("data_version"))
        or (item.publicly_releasable and not row.get("publicly_releasable"))
    ):
        raise ValueError("external evidence version or visibility mismatch")
    entities = set(item.entity_ids)
    if item.entity_id:
        entities.add(item.entity_id)
    if not entities or not entities.issubset(row.get("entity_ids", ())):
        raise ValueError("external evidence entity ownership mismatch")
    if not item.source_refs or not all(available_record(ref) for ref in row["sources"]) or any(
        not any(_matches_reference(ref, source) for source in row["sources"]) for ref in item.source_refs
    ):
        raise ValueError("external evidence source ownership mismatch")


def citation_targets(
    bundle: EvidenceBundle, dataset_id: str, cited_ids: Iterable[str],
) -> dict[str, dict[str, str | None]]:
    cited = set(cited_ids)
    targets = {}
    for item in bundle.evidence:
        if item.evidence_id not in cited:
            continue
        entity_id = item.entity_id or (item.entity_ids[0] if len(item.entity_ids) == 1 else None)
        if entity_id:
            targets[item.evidence_id] = {
                "dataset_id": dataset_id,
                "build_id": bundle.build_id,
                "entity_id": entity_id,
                "chunk_id": item.chunk_id,
            }
    return targets

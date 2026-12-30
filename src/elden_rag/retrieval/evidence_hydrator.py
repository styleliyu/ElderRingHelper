"""Runtime evidence hydration and fail-closed validation for Hybrid admission.

Vector payloads intentionally contain metadata only.  This module resolves the
small, typed evidence set from the read-only SQLite repository after entity
ranking and rejects candidates whose answer cannot be supported by the
declared evidence contract.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from types import MappingProxyType
from threading import Lock
import time
from typing import Any, Literal

from elden_rag.domain.evidence_priority import EvidencePriority
from elden_rag.retrieval.base import (
    StructuredFilters, allowed_stat_contexts, content_scope_allows, current_reader, current_record, numeric_bounds_allow,
)
from elden_rag.retrieval.fusion import FusedCandidate
from elden_rag.retrieval.tokenization import LexicalCandidate, normalize_text


EvidenceRelationshipMode = Literal["none", "confirmed_only", "direct_or_inference"]
_EVIDENCE_TOKENIZER = LexicalCandidate("evidence-bigram-v1", "evidence selection", "bigram")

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


@dataclass(frozen=True, slots=True)
class EvidenceContract:
    """Typed support requirements derived from a query plan."""

    intent: str
    evidence_types: tuple[str, ...]
    minimum_evidence_count: int = 1
    source_required: bool = True
    relationship_mode: EvidenceRelationshipMode = "none"
    required_relationship_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.minimum_evidence_count < 0:
            raise ValueError("minimum_evidence_count must be non-negative")
        if self.relationship_mode not in {"none", "confirmed_only", "direct_or_inference"}:
            raise ValueError("unsupported relationship_mode")
        object.__setattr__(
            self,
            "evidence_types",
            tuple(dict.fromkeys(str(value) for value in self.evidence_types if str(value))),
        )
        object.__setattr__(
            self,
            "required_relationship_ids",
            tuple(
                dict.fromkeys(
                    str(value)
                    for value in self.required_relationship_ids
                    if str(value)
                )
            ),
        )

    @property
    def strict(self) -> bool:
        return bool(self.evidence_types) and self.minimum_evidence_count > 0


@dataclass(frozen=True, slots=True)
class HydrationResult:
    """Hydrated candidates plus a deterministic rejection audit."""

    candidates: tuple[FusedCandidate, ...]
    evidence_by_entity: Mapping[str, tuple[str, ...]]
    rejected: Mapping[str, str]
    contract: EvidenceContract
    diagnostics: Mapping[str, Any] = field(default_factory=dict)
    # Rows are request-scoped materializations.  The outer and row mappings are
    # read-only so the response projection cannot accidentally mutate the
    # hydrator's validation input or a repository-owned object.
    evidence_rows_by_id: Mapping[str, Mapping[str, Any]] = field(
        default_factory=lambda: MappingProxyType({}), repr=False,
    )
    _entity_rows: Mapping[str, Mapping[str, Any]] = field(
        default_factory=lambda: MappingProxyType({}), repr=False, compare=False,
    )
    _entity_owner: object | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "evidence_rows_by_id", _readonly_rows(self.evidence_rows_by_id))
        object.__setattr__(self, "_entity_rows", _readonly_rows(self._entity_rows))

    @property
    def rejected_entity_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self.rejected))

    def as_dict(self) -> dict[str, Any]:
        return {
            "contract": {
                "intent": self.contract.intent,
                "evidence_types": list(self.contract.evidence_types),
                "minimum_evidence_count": self.contract.minimum_evidence_count,
                "source_required": self.contract.source_required,
                "relationship_mode": self.contract.relationship_mode,
                "required_relationship_ids": list(self.contract.required_relationship_ids),
            },
            "evidence_by_entity": {
                key: list(value) for key, value in sorted(self.evidence_by_entity.items())
            },
            "rejected": dict(sorted(self.rejected.items())),
            "candidate_entity_ids": [candidate.entity_id for candidate in self.candidates],
            "evidence_row_ids": sorted(self.evidence_rows_by_id),
            "diagnostics": dict(self.diagnostics),
        }


def evidence_contract_for_plan(plan: Any) -> EvidenceContract:
    """Return the minimum evidence type expected for one planned intent."""

    intent = str(getattr(getattr(plan, "intent", None), "value", getattr(plan, "intent", "generic")))
    filters = getattr(plan, "filters", None)
    stat_field = getattr(filters, "stat_field", None)
    theme = getattr(filters, "theme", None)
    subtype = getattr(filters, "subtype", None)
    relation = getattr(filters, "relation", None)
    # An entity-detail question may carry an inferred theme or statistic as a
    # retrieval hint, but its answer still needs entity-owned descriptive
    # evidence.  Keep the intent contract ahead of those inferred filters.
    if intent == "entity_detail":
        # A content lookup can be supported by the linked speaker's dialogue
        # or world text; requiring an unrelated name row loses that evidence.
        return EvidenceContract(intent, ("description", "entity_name", "alias", "npc_dialogue", "world_text", "location"))
    if intent == "exact_entity":
        return EvidenceContract(intent, ("description", "entity_name", "alias"))
    if intent == "location":
        diagnostics = getattr(plan, "diagnostics", {})
        if diagnostics.get("explicit_entity_types", False) and not diagnostics.get("explicit_filter_fields"):
            # A caller-selected result type is a scope boundary. It does not
            # ask for a location claim and must retain text linked to that
            # location, even when the source chunk is NPC dialogue.
            return EvidenceContract(intent, ("location", "description", "entity_name", "alias", "npc_dialogue", "world_text"))
        return EvidenceContract(intent, ("location",))
    if intent == "acquisition":
        return EvidenceContract(intent, ("acquisition",))
    if intent == "theme" or (theme and intent != "structured_filter"):
        return EvidenceContract(intent, ("theme_tag",))
    if intent == "structured_filter" and stat_field:
        return EvidenceContract(intent, ("stat",))
    if intent == "structured_filter" and relation:
        return EvidenceContract(intent, ("relationship",), relationship_mode="confirmed_only")
    if intent == "structured_filter":
        # A subtype/entity-type filter is a retrieval constraint, not proof
        # that the entity owns a theme fact.  Item records commonly expose
        # only item_description chunks, so asking the hydrator for theme_tag
        # here would reject a correctly retrieved structured target.
        if subtype:
            return EvidenceContract(intent, ("description", "entity_name", "alias"))
        return EvidenceContract(
            intent,
            ("description", "theme_tag", "acquisition", "location", "stat", "entity_name", "alias", "relationship"),
        )
    if intent == "relationship":
        return EvidenceContract(intent, ("relationship",), relationship_mode="confirmed_only")
    if intent == "empty":
        return EvidenceContract(intent, (), minimum_evidence_count=0, source_required=False)
    if intent == "multi_keyword":
        return EvidenceContract(
            intent,
            ("description", "theme_tag", "acquisition", "location", "stat", "entity_name", "alias", "relationship"),
        )
    return EvidenceContract(
        intent,
        ("description", "theme_tag", "acquisition", "location", "stat", "entity_name", "alias", "relationship"),
    )


def evidence_contract_type(raw: Mapping[str, Any]) -> str | None:
    """Map a repository row to the stable runtime evidence vocabulary."""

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


def _diagnostic_ids(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value else ()
    if not isinstance(value, Iterable) or isinstance(value, Mapping):
        return ()
    return tuple(dict.fromkeys(str(item) for item in value if str(item)))


def _required_relation_ids(
    candidate: FusedCandidate,
    *,
    contract: EvidenceContract | None = None,
) -> tuple[str, ...]:
    """Read relation IDs explicitly required by a fused candidate.

    Fusion keeps producer diagnostics under ``channel_diagnostics``.  Looking
    in both places lets endpoint-supplement candidates survive either the P1
    fusion or the rank-only Hybrid fusion without treating every incidental
    relation provenance ID as a required answer contract.
    """

    values: list[str] = []
    if contract is not None:
        values.extend(contract.required_relationship_ids)
    values.extend(_diagnostic_ids(candidate.diagnostics.get("required_relationship_ids")))
    channel_diagnostics = candidate.diagnostics.get("channel_diagnostics")
    if isinstance(channel_diagnostics, Mapping):
        for raw in channel_diagnostics.values():
            entries = raw if isinstance(raw, (list, tuple)) else (raw,)
            for entry in entries:
                if isinstance(entry, Mapping):
                    values.extend(_diagnostic_ids(entry.get("required_relationship_ids")))
    return tuple(dict.fromkeys(values))


def _readonly_rows(
    rows: Mapping[str, Mapping[str, Any]] | None,
) -> Mapping[str, Mapping[str, Any]]:
    """Copy loaded rows into a request-scoped, read-only mapping."""

    if not isinstance(rows, Mapping):
        return MappingProxyType({})
    copied: dict[str, Mapping[str, Any]] = {}
    for key, value in rows.items():
        row_id = str(key)
        if row_id and isinstance(value, Mapping):
            copied[row_id] = MappingProxyType(dict(value))
    return MappingProxyType(copied)


class EvidenceHydrator:
    """Hydrate candidates from SQLite and fail closed on unsupported claims."""

    def __init__(
        self,
        repository: Any,
        *,
        strict: bool = True,
        cache_size: int = 256,
        batch_size: int = 128,
    ) -> None:
        if cache_size < 0:
            raise ValueError("cache_size must be non-negative")
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        self.repository = repository
        self.strict = bool(strict)
        self.cache_size = int(cache_size)
        self.batch_size = int(batch_size)
        self._cache: OrderedDict[tuple[Any, ...], tuple[str, ...]] = OrderedDict()
        self._cache_lock = Lock()
        self._entity_owner = object()

    def entity_rows(self, result: HydrationResult | None) -> Mapping[str, Mapping[str, Any]]:
        """Only the hydrator that validated this response may reuse its entity rows."""
        if isinstance(result, HydrationResult) and result._entity_owner is self._entity_owner:
            return result._entity_rows
        return {}

    def hydrate(
        self,
        plan: Any,
        candidates: Sequence[FusedCandidate],
        *,
        contract: EvidenceContract | None = None,
        collect_timings: bool = False,
    ) -> HydrationResult:
        selected_contract = contract or evidence_contract_for_plan(plan)
        values = tuple(candidates)
        entity_ids = tuple(dict.fromkeys(candidate.entity_id for candidate in values))
        if not current_reader(self.repository):
            return HydrationResult((), dict.fromkeys(entity_ids, ()),
                                   dict.fromkeys(entity_ids, "unavailable_reader"), selected_contract)
        relations = tuple(_required_relation_ids(c, contract=selected_contract) for c in values)
        query_terms = _EVIDENCE_TOKENIZER.query_terms(str(getattr(plan, "normalized_query", "")))
        cache_keys = [
            self._cache_key(plan, c.entity_id, selected_contract, candidate_evidence_ids=c.evidence_ids,
                            required_relation_ids=required)
            for c, required in zip(values, relations)
        ]
        # Snapshot before inserting misses: a batch larger than the LRU must
        # not evict entries that this same batch has not yet consumed.
        with self._cache_lock:
            cached_values = {key:self._cache.get(key) for key in cache_keys}
            for key,cached in cached_values.items():
                if cached is not None:
                    self._cache.move_to_end(key)
        uncached_entities = {c.entity_id for c,key in zip(values,cache_keys) if cached_values[key] is None}
        hydration_timings: dict[str, float] = {}
        prefetched_rows: dict[str, Mapping[str, Any]] = {}
        entities, supplemental, diagnostics = self._prefetch(
            entity_ids,
            selected_contract,
            timing_sink=hydration_timings if collect_timings else None,
            evidence_rows=prefetched_rows,
            cached_entity_ids=frozenset(entity_ids)-uncached_entities,
            query_terms=query_terms,
            supplied={candidate.entity_id:candidate.evidence_ids for candidate in values},
            ranked_selection=not any(relations),
        )
        evidence_ids = tuple(
            dict.fromkeys(
                evidence_id
                for candidate, cache_key, required in zip(values, cache_keys, relations)
                for evidence_id in (
                    *required,
                    *(candidate.evidence_ids if not diagnostics.get('ranked_chunk_selection') else ()),
                    *(cached_values[cache_key] or ()),
                    *supplemental.get(candidate.entity_id, ()),
                )
                if evidence_id
            )
        )
        materialization_started = time.perf_counter() if collect_timings else 0.0
        # Chunk prefetch already materialized complete rows. Reuse those
        # request-local values instead of reading and JSON-decoding them again.
        # ID-only repository adapters retain the ordinary lookup path.
        evidence_map = {
            evidence_id: prefetched_rows[evidence_id]
            for evidence_id in evidence_ids if evidence_id in prefetched_rows
        }
        missing_ids = tuple(evidence_id for evidence_id in evidence_ids if evidence_id not in evidence_map)
        diagnostics["prefetched_evidence_count"] = len(evidence_map)
        get_many = getattr(self.repository, "get_evidence_many", None)
        if callable(get_many):
            for offset in range(0, len(missing_ids), self.batch_size * 8):
                batch = missing_ids[offset : offset + self.batch_size * 8]
                loaded = get_many(batch)
                if isinstance(loaded, Mapping):
                    evidence_map.update(
                        {
                            str(key): value
                            for key, value in loaded.items()
                            if isinstance(value, Mapping)
                        }
                    )
                diagnostics["evidence_batch_calls"] = int(
                    diagnostics.get("evidence_batch_calls", 0)
                ) + 1
        else:
            get_one = getattr(self.repository, "get_evidence", None)
            for evidence_id in missing_ids:
                if callable(get_one):
                    value = get_one(evidence_id)
                    if isinstance(value, Mapping):
                        evidence_map[evidence_id] = value
                    diagnostics["evidence_single_calls"] = int(
                        diagnostics.get("evidence_single_calls", 0)
                    ) + 1

        if not current_reader(self.repository):
            return HydrationResult((), dict.fromkeys(entity_ids, ()),
                                   dict.fromkeys(entity_ids, "unavailable_reader"), selected_contract)
        evidence_by_entity: dict[str, tuple[str, ...]] = {}
        rejected: dict[str, str] = {}
        hydrated: list[FusedCandidate] = []
        for candidate, cache_key, required in zip(values, cache_keys, relations):
            cached = cached_values[cache_key]
            # The cache saves the supplemental lookup, not the right to reuse
            # an old decision. The current batch already contains its rows.
            qualifying, reason = self._qualifying_from_rows(
                plan, candidate, selected_contract, entities.get(candidate.entity_id), evidence_map,
                cached if cached is not None else supplemental.get(candidate.entity_id, ()),
                query_terms=query_terms, required_relation_ids=required,
            )
            if cached is not None:
                diagnostics["cache_hits"] = int(diagnostics.get("cache_hits", 0)) + 1
                if reason or cached != qualifying:
                    with self._cache_lock:
                        self._cache.pop(cache_key, None)
            else:
                if qualifying and not reason:
                    self._cache_put(cache_key, qualifying)
                diagnostics["cache_misses"] = int(diagnostics.get("cache_misses", 0)) + 1
            evidence_by_entity[candidate.entity_id] = qualifying
            if self.strict and selected_contract.strict and reason:
                rejected[candidate.entity_id] = reason or "missing_required_evidence"
                continue
            if not qualifying and not selected_contract.strict:
                hydrated.append(candidate)
                continue
            candidate_diagnostics = dict(candidate.diagnostics)
            candidate_diagnostics["evidence_hydrated"] = True
            candidate_diagnostics["evidence_contract"] = {
                "intent": selected_contract.intent,
                "evidence_types": selected_contract.evidence_types,
                "minimum_evidence_count": selected_contract.minimum_evidence_count,
                "source_required": selected_contract.source_required,
                "relationship_mode": selected_contract.relationship_mode,
            }
            candidate_diagnostics["hydrated_evidence_count"] = len(qualifying)
            features = replace(candidate.features, evidence_count=len(qualifying))
            hydrated.append(
                replace(
                    candidate,
                    evidence_ids=qualifying,
                    diagnostics=candidate_diagnostics,
                    features=features,
                )
            )
        diagnostics.update(
            {
                "candidate_count": len(values),
                "unique_entity_count": len(entity_ids),
                "evidence_id_count": len(evidence_ids),
                "cache_size": self.cache_size,
            }
        )
        if collect_timings:
            hydration_timings["evidence_materialization_and_validation"] = max(
                0.0, (time.perf_counter() - materialization_started) * 1000.0
            )
            diagnostics["stage_timings_ms"] = {
                name: float(hydration_timings.get(name, 0.0))
                for name in (
                    "entity_prefetch",
                    "supplemental_id_prefetch",
                    "evidence_materialization_and_validation",
                )
            }
        else:
            # Do not expose a partially populated timing object when the
            # diagnostic switch is off; this keeps the regular response small.
            diagnostics.pop("stage_timings_ms", None)
        return HydrationResult(
            candidates=tuple(hydrated),
            evidence_by_entity=evidence_by_entity,
            rejected=rejected,
            contract=selected_contract,
            diagnostics=diagnostics,
            evidence_rows_by_id=evidence_map,
            _entity_owner=self._entity_owner,
            _entity_rows={
                c.entity_id: entities[c.entity_id] for c in hydrated if c.entity_id in entities
            },
        )

    # Read-only aliases make the component convenient for callers that name the
    # stage ``hydrate_candidates`` or ``admit`` in orchestration code.
    hydrate_candidates = hydrate
    admit = hydrate

    def _prefetch(
        self,
        entity_ids: Sequence[str],
        contract: EvidenceContract,
        *,
        timing_sink: MutableMapping[str, float] | None = None,
        evidence_rows: MutableMapping[str, Mapping[str, Any]] | None = None,
        cached_entity_ids: frozenset[str] = frozenset(),
        query_terms: Sequence[str] = (),
        supplied: Mapping[str, Sequence[str]] | None = None,
        ranked_selection: bool = True,
    ) -> tuple[
        dict[str, Mapping[str, Any]],
        dict[str, tuple[str, ...]],
        dict[str, Any],
    ]:
        """Load entity-owned supplemental IDs through bounded batch APIs."""

        ids = tuple(dict.fromkeys(str(value) for value in entity_ids if str(value)))
        diagnostics: dict[str, Any] = {
            "entity_batch_calls": 0,
            "chunk_batch_calls": 0,
            "structured_batch_calls": 0,
            "relation_batch_calls": 0,
            "evidence_batch_calls": 0,
            "evidence_single_calls": 0,
            "rows_read": 0,
            "cache_hits": 0,
            "cache_misses": 0,
        }
        entities: dict[str, Mapping[str, Any]] = {}
        entity_started = time.perf_counter() if timing_sink is not None else 0.0
        get_many = getattr(self.repository, "get_entities_many", None)
        if callable(get_many):
            loaded = get_many(ids)
            if isinstance(loaded, Mapping):
                entities = {
                    str(key): value
                    for key, value in loaded.items()
                    if isinstance(value, Mapping)
                }
            diagnostics["entity_batch_calls"] = 1 if ids else 0
        else:
            get_one = getattr(self.repository, "get_entity", None)
            for entity_id in ids:
                value = get_one(entity_id) if callable(get_one) else None
                if isinstance(value, Mapping):
                    entities[entity_id] = value

        if timing_sink is not None:
            timing_sink["entity_prefetch"] = max(
                0.0, (time.perf_counter() - entity_started) * 1000.0
            )

        supplemental_started = time.perf_counter() if timing_sink is not None else 0.0
        ids = tuple(eid for eid in ids if eid not in cached_entity_ids)
        supplemental: dict[str, list[str]] = {entity_id: [] for entity_id in ids}
        allowed = set(contract.evidence_types)
        ranked = getattr(self.repository,'ranked_chunk_evidence',None)
        chunk_only = allowed <= {*_CHUNK_EVIDENCE_TYPES.values(),'alias'}
        if ids and ranked_selection and chunk_only and not contract.required_relationship_ids and contract.relationship_mode=='none' and callable(ranked):
            result = ranked({eid:entities[eid] for eid in ids if eid in entities},
                            query_terms=query_terms,supplied=dict(supplied or {}),
                            content_types=frozenset(key for key,value in _CHUNK_EVIDENCE_TYPES.items() if value in allowed),
                            source_required=contract.source_required,limit=max(contract.minimum_evidence_count,3))
            if result is not None:
                selected,rows = result
                if evidence_rows is not None:
                    evidence_rows.update(rows)
                diagnostics.update(ranked_chunk_selection=True,chunk_batch_calls=1,rows_read=len({row['chunk_id'] for row in rows.values()}))
                if timing_sink is not None:
                    timing_sink['supplemental_id_prefetch'] = max(0.0,(time.perf_counter()-supplemental_started)*1000.0)
                return entities,selected,diagnostics

        def add_rows(
            values: Mapping[str, Iterable[Mapping[str, Any]]] | None,
            key: str,
        ) -> None:
            if not isinstance(values, Mapping):
                return
            for entity_id, rows in values.items():
                target = supplemental.get(str(entity_id))
                if target is None:
                    continue
                for row in rows or ():
                    evidence_id = row.get(key) if isinstance(row, Mapping) else None
                    if evidence_id and str(evidence_id) not in target:
                        target.append(str(evidence_id))
                    if (
                        evidence_rows is not None
                        and key == "evidence_id"
                        and isinstance(row, Mapping)
                        and {"chunk_id", "evidence_id", "content_type", "entity_ids", "sources", "text", "title", "publicly_releasable"} <= row.keys()
                    ):
                        value = {"evidence_type": "chunk", **row}
                        evidence_rows[str(row["evidence_id"])] = value
                        evidence_rows[str(row["chunk_id"])] = value
                    diagnostics["rows_read"] = int(diagnostics["rows_read"]) + 1

        if allowed & {"description", "entity_name", "location", "npc_dialogue", "world_text", "alias"}:
            typed_batch = getattr(self.repository, 'chunks_for_evidence', None)
            batch = getattr(self.repository, "chunks_for_entities", None)
            if callable(typed_batch):
                content_types = frozenset(key for key,value in _CHUNK_EVIDENCE_TYPES.items() if value in allowed)
                add_rows(typed_batch(ids, content_types=content_types, limit=10000), 'evidence_id')
                diagnostics['chunk_batch_calls'] = 1 if ids else 0
            elif callable(batch):
                add_rows(batch(ids, limit=10000), "evidence_id")
                diagnostics["chunk_batch_calls"] = 1 if ids else 0
            else:
                for entity_id in ids:
                    rows = self.repository.chunks_for_entity(entity_id, limit=10000)
                    add_rows({entity_id: rows}, "evidence_id")

        if "acquisition" in allowed:
            batch = getattr(self.repository, "acquisitions_for_entities", None)
            if callable(batch):
                add_rows(batch(ids), "acquisition_id")
                diagnostics["structured_batch_calls"] = int(diagnostics["structured_batch_calls"]) + (1 if ids else 0)
            else:
                rows_by_entity: dict[str, tuple[Mapping[str, Any], ...]] = {}
                for entity_id in ids:
                    rows_by_entity[entity_id] = tuple(
                        row for row in self._acquisitions if str(row.get("entity_id") or "") == entity_id
                    )
                add_rows(rows_by_entity, "acquisition_id")

        if "stat" in allowed:
            batch = getattr(self.repository, "stats_for_entities", None)
            if callable(batch):
                add_rows(batch(ids), "stat_id")
                diagnostics["structured_batch_calls"] = int(diagnostics["structured_batch_calls"]) + (1 if ids else 0)
            else:
                rows_by_entity = {
                    entity_id: tuple(
                        row for row in self._stats if str(row.get("entity_id") or "") == entity_id
                    )
                    for entity_id in ids
                }
                add_rows(rows_by_entity, "stat_id")

        if "theme_tag" in allowed:
            batch = getattr(self.repository, "facts_for_entities", None)
            if callable(batch):
                values = batch(ids)
                filtered = {
                    entity_id: tuple(
                        row for row in rows
                        if row.get("fact_type") == "theme_tag"
                    )
                    for entity_id, rows in values.items()
                }
                add_rows(filtered, "fact_id")
                diagnostics["structured_batch_calls"] = int(diagnostics["structured_batch_calls"]) + (1 if ids else 0)
            else:
                rows_by_entity = {
                    entity_id: tuple(
                        row for row in self._facts
                        if str(row.get("entity_id") or "") == entity_id
                        and row.get("fact_type") == "theme_tag"
                    )
                    for entity_id in ids
                }
                add_rows(rows_by_entity, "fact_id")

        if "relationship" in allowed:
            batch = getattr(self.repository, "relations_for_entities", None)
            if callable(batch):
                add_rows(batch(ids, limit=10000), "relationship_id")
                diagnostics["relation_batch_calls"] = 1 if ids else 0
            else:
                rows_by_entity = {
                    entity_id: self.repository.relations_for_entity(entity_id, limit=10000)
                    for entity_id in ids
                }
                add_rows(rows_by_entity, "relationship_id")
        if timing_sink is not None:
            timing_sink["supplemental_id_prefetch"] = max(
                0.0, (time.perf_counter() - supplemental_started) * 1000.0
            )
        return entities, {key: tuple(dict.fromkeys(value)) for key, value in supplemental.items()}, diagnostics

    def _qualifying_from_rows(
        self,
        plan: Any,
        candidate: FusedCandidate,
        contract: EvidenceContract,
        entity: Mapping[str, Any] | None,
        evidence_map: Mapping[str, Mapping[str, Any]],
        supplemental: Sequence[str],
        *,
        query_terms: Sequence[str],
        required_relation_ids: Sequence[str],
    ) -> tuple[tuple[str, ...], str | None]:
        entity_id = candidate.entity_id
        if not current_record(self.repository, entity, entity_id):
            return (), "unknown_entity"
        if not self._entity_scope_allowed(entity, plan):
            return (), "entity_scope_mismatch"
        evidence_ids = tuple(
            dict.fromkeys(
                (*required_relation_ids, *candidate.evidence_ids, *supplemental)
            )
        )
        if not required_relation_ids:
            supplied_order = {value: index for index, value in enumerate(candidate.evidence_ids)}
            priority = EvidencePriority.for_entity(entity)

            def relevance(evidence_id: str) -> int:
                raw = evidence_map.get(evidence_id) or {}
                if raw.get("evidence_type") != "chunk":
                    return 0
                text = normalize_text(str(raw.get("text") or ""))
                return sum(term in text for term in query_terms)

            evidence_ids = tuple(
                sorted(
                    evidence_ids,
                    key=lambda evidence_id: (
                        priority.record(evidence_map.get(evidence_id)),
                        -relevance(evidence_id),
                        supplied_order.get(evidence_id, len(supplied_order)),
                        evidence_id,
                    ),
                )
            )
        qualifying: list[str] = []
        allowed = set(contract.evidence_types)
        for evidence_id in evidence_ids:
            raw = evidence_map.get(evidence_id)
            if not isinstance(raw, Mapping):
                continue
            if not self._row_allowed(raw, entity_id, plan, contract, evidence_id):
                continue
            if evidence_contract_type(raw) not in allowed:
                continue
            qualifying.append(evidence_id)
            if (
                len(qualifying) >= max(contract.minimum_evidence_count, 3)
                and set(required_relation_ids).issubset(qualifying)
            ):
                break
        if required_relation_ids and contract.relationship_mode in {"confirmed_only", "direct_or_inference"}:
            if not set(required_relation_ids).issubset(qualifying):
                return tuple(qualifying), "missing_required_relation_evidence"
        if len(qualifying) < contract.minimum_evidence_count:
            return tuple(qualifying), "missing_or_invalid_evidence"
        return tuple(qualifying), None

    def _cache_key(
        self,
        plan: Any,
        entity_id: str,
        contract: EvidenceContract,
        *,
        candidate_evidence_ids: Sequence[str] = (),
        required_relation_ids: Sequence[str] = (),
    ) -> tuple[Any, ...]:
        return (
            str(getattr(self.repository, "build_id", "unknown-build")),
            getattr(self.repository, "acquisition_revision", ""),
            entity_id,
            contract.intent,
            contract.evidence_types,
            contract.minimum_evidence_count,
            contract.source_required,
            contract.relationship_mode,
            contract.required_relationship_ids,
            str(getattr(plan, "content_scope", "all")),
            str(getattr(plan, "stat_context", "any")),
            getattr(plan, "filters").values() if isinstance(getattr(plan, "filters", None), StructuredFilters) else (),
            str(getattr(plan, "normalized_query", "")),
            tuple(dict.fromkeys(str(value) for value in candidate_evidence_ids if str(value))),
            tuple(dict.fromkeys(str(value) for value in required_relation_ids if str(value))),
        )

    def _cache_put(self, key: tuple[Any, ...], value: tuple[str, ...]) -> None:
        if self.cache_size == 0:
            return
        with self._cache_lock:
            self._cache[key] = tuple(value)
            self._cache.move_to_end(key)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)

    def _qualifying_evidence(
        self,
        plan: Any,
        candidate: FusedCandidate,
        contract: EvidenceContract,
    ) -> tuple[tuple[str, ...], str | None]:
        entity_id = candidate.entity_id
        entity = self.repository.get_entity(entity_id)
        if not current_record(self.repository, entity, entity_id):
            return (), "unknown_entity"
        if not self._entity_scope_allowed(entity, plan):
            return (), "entity_scope_mismatch"
        supplied = tuple(str(value) for value in candidate.evidence_ids if str(value))
        required_relation_ids = _required_relation_ids(candidate, contract=contract)
        candidates = list(
            dict.fromkeys(
                (
                    *required_relation_ids,
                    *supplied,
                    *self._supplemental_ids(entity_id, contract),
                )
            )
        )
        qualifying: list[str] = []
        seen: set[str] = set()
        for evidence_id in candidates:
            if evidence_id in seen:
                continue
            seen.add(evidence_id)
            raw = self.repository.get_evidence(evidence_id)
            if not isinstance(raw, Mapping):
                continue
            if not self._row_allowed(raw, entity_id, plan, contract, evidence_id):
                continue
            if evidence_contract_type(raw) not in set(contract.evidence_types):
                continue
            qualifying.append(evidence_id)
            if (
                len(qualifying) >= max(contract.minimum_evidence_count, 1)
                and set(required_relation_ids).issubset(qualifying)
            ):
                break
        if required_relation_ids and contract.relationship_mode in {"confirmed_only", "direct_or_inference"}:
            if not set(required_relation_ids).issubset(qualifying):
                return tuple(qualifying), "missing_required_relation_evidence"
        if len(qualifying) < contract.minimum_evidence_count:
            return tuple(qualifying), "missing_or_invalid_evidence"
        return tuple(qualifying), None

    def _entity_scope_allowed(self, entity: Mapping[str, Any], plan: Any) -> bool:
        scope = str(getattr(plan, "content_scope", "all"))
        return content_scope_allows(entity.get("is_dlc"), scope)  # type: ignore[arg-type]

    def _row_allowed(
        self,
        raw: Mapping[str, Any],
        entity_id: str,
        plan: Any,
        contract: EvidenceContract,
        evidence_id: str,
    ) -> bool:
        if not _supports_entity(raw, entity_id) or not current_record(self.repository, raw, entity_id):
            return False
        kind = raw.get("evidence_type")
        if kind == "chunk":
            if ("chunk_id" in raw or "evidence_id" in raw) and evidence_id not in (raw.get("chunk_id"), raw.get("evidence_id")):
                return False
        else:
            field = {"relation": "relationship_id", "stat": "stat_id", "fact": "fact_id",
                     "acquisition": "acquisition_id"}.get(kind)
            if field and raw.get(field, evidence_id) != evidence_id:
                return False
        for part in ("source_ref", "payload"):
            if isinstance(raw.get(part), Mapping) and not current_record(self.repository, raw[part], entity_id):
                return False
        if contract.source_required and not _has_source(raw):
            return False
        if (
            bool(getattr(self.repository, "public_only", False))
            and raw.get("publicly_releasable") is not None
            and not bool(raw.get("publicly_releasable"))
        ):
            return False
        raw_type = str(raw.get("evidence_type") or "")
        if raw_type == "stat":
            context = str(raw.get("context") or "")
            requested = str(getattr(plan, "stat_context", "any"))
            if context not in allowed_stat_contexts(requested):  # type: ignore[arg-type]
                return False
            filters = getattr(plan, "filters", None)
            if isinstance(filters, StructuredFilters) and not numeric_bounds_allow(raw, filters):
                return False
        if raw_type == "relation":
            certainty = str(raw.get("certainty") or "").casefold()
            assertion_type = str(raw.get("assertion_type") or "").casefold()
            if contract.relationship_mode == "confirmed_only" and certainty != "confirmed":
                return False
            if contract.relationship_mode == "direct_or_inference":
                if assertion_type == "direct_fact":
                    if certainty != "confirmed":
                        return False
                elif assertion_type == "plot_inference":
                    if (
                        certainty != "high"
                        or not str(raw.get("inference_note") or "").strip()
                    ):
                        return False
                else:
                    return False
        requested_scope = str(getattr(plan, "content_scope", "all"))
        if requested_scope != "all":
            # Chunks can intentionally have an unknown DLC bit; ownership is
            # the authoritative scope boundary and was checked above.
            raw_scope = raw.get("is_dlc")
            if raw_type != "chunk" and raw_scope is not None and not content_scope_allows(raw_scope, requested_scope):
                return False
        return True

    def _supplemental_ids(self, entity_id: str, contract: EvidenceContract) -> tuple[str, ...]:
        allowed = set(contract.evidence_types)
        values: list[str] = []
        if allowed & {"description", "entity_name", "location", "npc_dialogue", "world_text", "alias"}:
            values.extend(
                str(row.get("evidence_id"))
                for row in self.repository.chunks_for_entity(entity_id, limit=10000)
                if row.get("evidence_id")
            )
        if "acquisition" in allowed:
            values.extend(
                str(row.get("acquisition_id"))
                for row in self._acquisitions
                if str(row.get("entity_id") or "") == entity_id and row.get("acquisition_id")
            )
        if "stat" in allowed:
            values.extend(
                str(row.get("stat_id"))
                for row in self._stats
                if str(row.get("entity_id") or "") == entity_id and row.get("stat_id")
            )
        if "theme_tag" in allowed:
            values.extend(
                str(row.get("fact_id"))
                for row in self._facts
                if str(row.get("entity_id") or "") == entity_id
                and row.get("fact_type") == "theme_tag"
                and row.get("fact_id")
            )
        if "relationship" in allowed:
            values.extend(
                str(row.get("relationship_id"))
                for row in self.repository.relations_for_entity(entity_id, limit=10000)
                if row.get("relationship_id")
            )
        return tuple(dict.fromkeys(values))

    @cached_property
    def _facts(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.repository.iter_facts())

    @cached_property
    def _stats(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.repository.iter_stats())

    @cached_property
    def _acquisitions(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.repository.iter_acquisitions())


__all__ = [
    "EvidenceContract",
    "EvidenceHydrator",
    "HydrationResult",
    "evidence_contract_for_plan",
    "evidence_contract_type",
]

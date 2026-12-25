"""Deterministic, fail-closed selection of answer evidence.

The selector consumes already retrieved evidence only.  It has no repository
handle and never performs a second lookup.  That boundary is important: a
public or remote answer request must not be able to recover restricted local
text by asking the bundle stage for more rows.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
import hashlib
import json
import math
import unicodedata
from typing import Any, Literal

from elden_rag.domain.answer import Evidence, EvidenceBundle

from .evidence_scope import (
    chunk_evidence_type,
    conflict_key,
    matches_stat_configuration,
    repeated_stat_observation,
)
from .token_budget import (
    TOKEN_ESTIMATOR_VERSION,
    TRUNCATION_MARKER,
    TokenBudget,
    TokenUsage,
    estimate_evidence_tokens,
    estimate_text_tokens,
    truncate_text_to_budget,
)


SelectionStatus = Literal["ready", "no_evidence", "insufficient_evidence"]

_STRENGTH_PRIORITY = {"direct": 3, "cooccurrence": 2, "inference": 1}
_KIND_PRIORITY = {"structured_fact": 3, "relationship": 2, "original_text": 1}
_TYPE_PRIORITY = {
    "relationship": 5,
    "acquisition": 4,
    "stat": 4,
    "theme_tag": 4,
    "location": 3,
    "description": 2,
    "npc_dialogue": 2,
    "world_text": 2,
    "entity_name": 1,
    "alias": 1,
}

_SOURCE_FIELDS = (
    "source_id",
    "kind",
    "captured_at",
    "dataset",
    "file",
    "path",
    "record_ids",
    "repository_url",
    "revision",
    "table",
    "url",
    "license",
    "usage_restrictions",
)


def _as_mapping(value: Any) -> dict[str, Any] | None:
    if isinstance(value, Mapping):
        return dict(value)
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump(mode="python")
        return dict(dumped) if isinstance(dumped, Mapping) else None
    return None


def _tuple_strings(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,) if value else ()
    if not isinstance(value, Sequence):
        return ()
    result: list[str] = []
    for item in value:
        if item is None:
            continue
        text = str(item)
        if text:
            result.append(text)
    return tuple(dict.fromkeys(result))


def _values(value: Any) -> tuple[Any, ...]:
    """Treat one mapping/model as one value instead of iterating its keys."""

    if value is None:
        return ()
    if isinstance(value, (Mapping, Evidence, EvidenceCandidate)) or hasattr(value, "model_dump"):
        return (value,)
    if isinstance(value, str):
        return (value,)
    if isinstance(value, Sequence):
        return tuple(value)
    return (value,)


def _source_mappings(value: Any) -> tuple[dict[str, Any], ...]:
    if value is None:
        return ()
    values: Sequence[Any]
    if isinstance(value, Mapping) or isinstance(value, str) or hasattr(value, "model_dump"):
        values = (value,)
    elif isinstance(value, Sequence):
        values = value
    else:
        return ()
    result: list[dict[str, Any]] = []
    for source in values:
        if isinstance(source, str):
            if source:
                result.append({"source_id": source})
            continue
        mapped = _as_mapping(source)
        if mapped is None:
            continue
        item = {key: mapped[key] for key in _SOURCE_FIELDS if key in mapped}
        # Relationship evidence sometimes exposes a public URL/record list
        # under names used by the P0 nested evidence contract.
        if "url" not in item and mapped.get("source_url"):
            item["url"] = mapped["source_url"]
        if "table" not in item and mapped.get("source_table"):
            item["table"] = mapped["source_table"]
        if "record_ids" not in item and mapped.get("source_record_ids"):
            item["record_ids"] = mapped["source_record_ids"]
        if "record_ids" in item:
            item["record_ids"] = _tuple_strings(item["record_ids"])
        if item:
            result.append(item)
    return tuple(result)


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return json.dumps(str(value), ensure_ascii=False, separators=(",", ":"))


def _normalise_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _evidence_type(raw: Mapping[str, Any]) -> str:
    raw_type = str(raw.get("evidence_type") or raw.get("type") or "")
    if raw_type == "chunk":
        return chunk_evidence_type(raw.get("content_type"))
    if raw_type == "fact":
        return "theme_tag" if raw.get("fact_type") == "theme_tag" else "structured_fact"
    if raw_type in {"relation", "relationship"}:
        return "relationship"
    if raw_type in {"acquisition", "stat"}:
        return raw_type
    return raw_type or "text"


def _structured_fact(raw: Mapping[str, Any], *, raw_type: str) -> dict[str, Any] | None:
    value = raw.get("structured_fact")
    if value is None:
        value = raw.get("payload")
    if value is None:
        value = raw.get("fact")
    if value is None and raw_type == "fact":
        value = {
            key: raw.get(key)
            for key in ("fact_id", "fact_type", "theme", "subtype", "relation", "basis", "include_in_build")
            if raw.get(key) is not None
        }
    if value is None and raw_type == "stat":
        value = {
            key: raw.get(key)
            for key in (
                "stat_id",
                "form_id",
                "configuration_id",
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
            )
            if raw.get(key) is not None
        }
    if value is None and raw_type == "acquisition":
        value = {
            key: raw.get(key)
            for key in (
                "acquisition_id",
                "route_id",
                "source_entity_id",
                "region",
                "location",
                "acquisition_type",
                "source_entity",
                "requirements",
                "prerequisites",
                "earliest_stage",
                "is_repeatable",
            )
            if raw.get(key) is not None
        }
    if value is None and raw_type == "relation":
        value = {
            key: raw.get(key)
            for key in (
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
            )
            if raw.get(key) is not None
        }
    if value is None:
        return None
    if isinstance(value, Mapping):
        return dict(value)
    return {"value": value}


def coerce_evidence(
    value: Evidence | Mapping[str, Any] | Any,
    *,
    entity_id: str | None = None,
    build_id: str | None = None,
) -> Evidence:
    """Convert a SearchResponse/repository row into the P3 Evidence model."""

    if isinstance(value, Evidence):
        updates: dict[str, Any] = {}
        if entity_id and not value.entity_id and entity_id not in value.entity_ids:
            raise ValueError("evidence does not identify the selected entity")
        if build_id and value.build_id is None:
            updates["build_id"] = build_id
        return value.model_copy(update=updates) if updates else value
    raw = _as_mapping(value)
    if raw is None:
        raise TypeError("evidence candidate must be an Evidence or mapping")

    raw_type = str(raw.get("evidence_type") or raw.get("type") or "")
    evidence_id = str(
        raw.get("evidence_id")
        or raw.get("fact_id")
        or raw.get("stat_id")
        or raw.get("acquisition_id")
        or raw.get("relationship_id")
        or raw.get("chunk_id")
        or ""
    )
    if not evidence_id:
        raise ValueError("evidence candidate has no stable evidence ID")

    entity_ids = _tuple_strings(raw.get("entity_ids"))
    if not entity_ids:
        entity_ids = _tuple_strings(
            (
                raw.get("source_entity_id"),
                raw.get("target_entity_id"),
            )
            if raw_type in {"relation", "relationship"}
            else (raw.get("entity_id") or entity_id,)
        )
    only_owner = entity_ids[0] if len(entity_ids) == 1 else ""
    resolved_entity_id = str(raw.get("entity_id") or entity_id or only_owner) or None

    text = raw.get("text")
    if text is None and raw_type == "fact" and isinstance(raw.get("evidence"), str):
        text = raw["evidence"]
    if text is not None:
        text = str(text)
    structured_fact = _structured_fact(raw, raw_type=raw_type)
    kind = raw.get("evidence_kind")
    if kind is None:
        if raw_type in {"relation", "relationship"}:
            kind = "relationship"
        elif structured_fact is not None and not text:
            kind = "structured_fact"
        else:
            kind = "original_text"
    strength = raw.get("strength") or raw.get("evidence_strength")
    if strength is None and raw_type in {"relation", "relationship"}:
        strength = "direct" if (
            str(raw.get("certainty") or "").casefold() == "confirmed"
            or str(raw.get("assertion_type") or "") == "direct_fact"
        ) else "inference"
    if strength is None:
        strength = "direct"
    sources = _source_mappings(
        raw.get("source_refs")
        if raw.get("source_refs") is not None
        else raw.get("sources", raw.get("source_ref"))
    )
    if not sources:
        raise ValueError("evidence candidate has no source reference")
    public_value = raw.get("publicly_releasable")
    publicly_releasable = public_value if isinstance(public_value, bool) else False

    payload: dict[str, Any] = {
        "evidence_id": evidence_id,
        "chunk_id": raw.get("chunk_id"),
        "entity_id": resolved_entity_id,
        "entity_ids": entity_ids,
        "evidence_type": _evidence_type(raw),
        "evidence_kind": kind,
        "text": text,
        "structured_fact": structured_fact,
        "source_refs": sources,
        "game_version": raw.get("game_version"),
        "data_version": raw.get("data_version"),
        "build_id": raw.get("build_id") or build_id,
        "strength": strength,
        "publicly_releasable": publicly_releasable,
    }
    # Pydantic's strict model rejects unknown values; leaving ``None`` fields
    # in place is intentional because the aliases above are already resolved.
    return Evidence.model_validate(payload)


@dataclass(frozen=True, slots=True)
class EvidenceCandidate:
    """One evidence item plus retrieval provenance used only for ranking."""

    evidence: Evidence
    retrieval_rank: int = 0
    retrieval_score: float = 0.0
    result_id: str | None = None
    entity_id: str | None = None
    channels: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    conflict_group_id: str | None = None
    weak_result: bool = False
    configuration_matches: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.evidence, Evidence):
            raise TypeError("EvidenceCandidate.evidence must be Evidence")
        if type(self.retrieval_rank) is not int or self.retrieval_rank < 0:
            raise ValueError("retrieval_rank must be a non-negative integer")
        if not math.isfinite(float(self.retrieval_score)):
            raise ValueError("retrieval_score must be finite")
        object.__setattr__(self, "channels", tuple(dict.fromkeys(str(item) for item in self.channels if str(item))))
        object.__setattr__(self, "reasons", tuple(dict.fromkeys(str(item) for item in self.reasons if str(item))))
        if self.entity_id is None:
            object.__setattr__(self, "entity_id", self.evidence.entity_id)

    @classmethod
    def from_evidence(cls, evidence: Evidence, *, retrieval_rank: int = 0, **kwargs: Any) -> "EvidenceCandidate":
        return cls(evidence=evidence, retrieval_rank=retrieval_rank, **kwargs)

    @property
    def evidence_id(self) -> str:
        return self.evidence.evidence_id


@dataclass(frozen=True, slots=True)
class EvidenceSelection:
    """Selected Evidence and a JSON-safe audit of the selection decision."""

    evidence: tuple[Evidence, ...]
    status: SelectionStatus
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    @property
    def selected(self) -> tuple[Evidence, ...]:
        return self.evidence

    @property
    def evidence_ids(self) -> tuple[str, ...]:
        return tuple(item.evidence_id for item in self.evidence)

    @property
    def token_usage(self) -> Mapping[str, Any]:
        value = self.diagnostics.get("token_budget", {})
        return value if isinstance(value, Mapping) else {}

    def __iter__(self):
        return iter(self.evidence)

    def __len__(self) -> int:
        return len(self.evidence)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "evidence_ids": list(self.evidence_ids),
            "diagnostics": dict(self.diagnostics),
        }


def _candidate_from_value(
    value: Any,
    *,
    index: int,
    entity_id: str | None = None,
    result_id: str | None = None,
    score: float = 0.0,
    channels: Sequence[str] = (),
    reasons: Sequence[str] = (),
    weak_result: bool = False,
    build_id: str | None = None,
    configurations: Sequence[Mapping[str, Any]] = (),
) -> EvidenceCandidate:
    if isinstance(value, EvidenceCandidate):
        if not matches_stat_configuration(value.evidence, entity_id, configurations):
            return replace(value, configuration_matches=False)
        return value
    evidence = coerce_evidence(value, entity_id=entity_id, build_id=build_id)
    mapped = _as_mapping(value) or {}
    raw_rank = mapped.get("retrieval_rank", mapped.get("rank", index))
    try:
        rank = int(raw_rank)
    except (TypeError, ValueError):
        rank = index
    raw_score = mapped.get("retrieval_score", mapped.get("score", score))
    try:
        numeric_score = float(raw_score if raw_score is not None else score)
    except (TypeError, ValueError):
        numeric_score = 0.0
    return EvidenceCandidate(
        evidence=evidence,
        retrieval_rank=max(rank, 0),
        retrieval_score=numeric_score,
        result_id=result_id,
        entity_id=entity_id or evidence.entity_id,
        channels=tuple(channels),
        reasons=tuple(reasons),
        conflict_group_id=(
            str(mapped["conflict_group_id"])
            if mapped.get("conflict_group_id") is not None
            else None
        ),
        weak_result=weak_result,
        configuration_matches=matches_stat_configuration(evidence, entity_id, configurations),
    )


def _candidate_inputs(source: Any) -> Iterable[tuple[Any, dict[str, Any]]]:
    """Keep retrieval context until validation, including for malformed records."""
    if isinstance(source, EvidenceBundle):
        for item in source.evidence:
            yield item, {}
        return
    mapped = _as_mapping(source)
    if mapped is not None and ("groups" in mapped or "weak_results" in mapped):
        for key, weak in (("groups", False), ("weak_results", True)):
            for group in _values(mapped.get(key)):
                group_map = _as_mapping(group) or {}
                for result in _values(group_map.get("results", group_map if weak else ())):
                    row = _as_mapping(result) or {}
                    context = {
                        "entity_id": str(row["entity_id"]) if row.get("entity_id") is not None else None,
                        "result_id": str(row.get("group_id") or group_map.get("group_id") or "") or None,
                        "score": row.get("score") or 0.0,
                        "channels": _tuple_strings(row.get("channels")),
                        "reasons": _tuple_strings(row.get("reasons")),
                        "weak_result": weak,
                        "build_id": mapped.get("build_id"),
                        "configurations": _values(row.get("matching_configurations")),
                    }
                    for value in _values(row.get("evidence")):
                        yield value, context
        return
    if mapped is not None and "evidence" in mapped:
        for value in _values(mapped.get("evidence")):
            yield value, {"build_id": mapped.get("build_id")}
        return
    if isinstance(source, (Evidence, EvidenceCandidate, Mapping)) or (mapped is not None and "evidence_id" in mapped):
        yield source, {}
        return
    if isinstance(source, str) or not isinstance(source, Iterable):
        raise TypeError("evidence source must be a SearchResponse, EvidenceBundle, or iterable")
    for item in source:
        yield item, {}


def iter_evidence_candidates(source: Any) -> tuple[EvidenceCandidate, ...]:
    """Extract candidates from an EvidenceBundle, SearchResponse, or sequence."""
    return tuple(
        _candidate_from_value(value, index=index, **context)
        for index, (value, context) in enumerate(_candidate_inputs(source))
    )


def _identity_scope(evidence: Evidence) -> tuple[str, ...]:
    values = evidence.entity_ids or ((evidence.entity_id,) if evidence.entity_id else ())
    return tuple(sorted(dict.fromkeys(str(value) for value in values if str(value))))


def _version_scope(evidence: Evidence) -> tuple[str, ...]:
    return (
        str(evidence.build_id or "<unknown-build>"),
        str(evidence.data_version or "<unknown-data>"),
        str(evidence.game_version or "<unknown-game>"),
    )


def _content_key(evidence: Evidence) -> tuple[Any, ...]:
    content = {
        "text": _normalise_text(evidence.text or ""),
        "structured_fact": evidence.structured_fact,
    }
    return (
        _identity_scope(evidence),
        _version_scope(evidence),
        evidence.evidence_kind,
        evidence.evidence_type,
        _canonical_json(content),
    )


def _merge_evidence_provenance(primary: Evidence, duplicate: Evidence) -> Evidence:
    """Keep one citeable evidence ID while retaining every stable source pointer."""

    source_refs = tuple(
        value
        for _, value in sorted(
            {
                _canonical_json(source.model_dump(mode="json", exclude_none=True)): source
                for source in (*primary.source_refs, *duplicate.source_refs)
            }.items(),
            key=lambda item: item[0],
        )
    )
    entity_ids = tuple(
        sorted(
            {
                *(str(value) for value in primary.entity_ids if str(value)),
                *(str(value) for value in duplicate.entity_ids if str(value)),
                *((primary.entity_id,) if primary.entity_id else ()),
                *((duplicate.entity_id,) if duplicate.entity_id else ()),
            }
        )
    )
    return primary.model_copy(
        update={
            "source_refs": source_refs,
            "entity_ids": entity_ids,
            "publicly_releasable": bool(
                primary.publicly_releasable and duplicate.publicly_releasable
            ),
        }
    )


def _merge_candidate_provenance(
    primary: EvidenceCandidate,
    duplicate: EvidenceCandidate,
) -> EvidenceCandidate:
    return replace(
        primary,
        evidence=_merge_evidence_provenance(primary.evidence, duplicate.evidence),
        channels=tuple(dict.fromkeys((*primary.channels, *duplicate.channels))),
        reasons=tuple(dict.fromkeys((*primary.reasons, *duplicate.reasons))),
    )


def _conflict_group_key(candidate: EvidenceCandidate) -> str | None:
    if candidate.conflict_group_id:
        boundary = _canonical_json(
            (_identity_scope(candidate.evidence), _version_scope(candidate.evidence))
        )
        boundary_id = hashlib.sha256(boundary.encode("utf-8")).hexdigest()[:12]
        return "explicit:" + candidate.conflict_group_id + ":" + boundary_id
    if candidate.evidence.structured_fact is None:
        return None
    slot = _canonical_json(conflict_key(candidate.evidence))
    return "auto:" + hashlib.sha256(slot.encode("utf-8")).hexdigest()[:16]


def _priority_key(candidate: EvidenceCandidate) -> tuple[Any, ...]:
    evidence = candidate.evidence
    return (
        -_STRENGTH_PRIORITY.get(evidence.strength, 0),
        -_KIND_PRIORITY.get(evidence.evidence_kind, 0),
        -_TYPE_PRIORITY.get(evidence.evidence_type, 0),
        int(candidate.weak_result),
        -float(candidate.retrieval_score),
        int(candidate.retrieval_rank),
        evidence.evidence_id,
        candidate.result_id or "",
    )


def _audit_entry(
    candidate: EvidenceCandidate,
    *,
    decision: Literal["selected", "discarded"],
    reason: str,
    token_count: int | None = None,
    truncated: bool = False,
) -> dict[str, Any]:
    evidence = candidate.evidence
    return {
        "evidence_id": evidence.evidence_id,
        "decision": decision,
        "reason": reason,
        "retrieval_rank": candidate.retrieval_rank,
        "retrieval_score": float(candidate.retrieval_score),
        "entity_ids": list(_identity_scope(evidence)),
        "build_id": evidence.build_id,
        "game_version": evidence.game_version,
        "data_version": evidence.data_version,
        "evidence_type": evidence.evidence_type,
        "evidence_kind": evidence.evidence_kind,
        "strength": evidence.strength,
        "token_count": token_count,
        "truncated": truncated,
        "conflict_group_id": _conflict_group_key(candidate),
    }


def _fit_evidence_to_budget(evidence: Evidence, remaining_tokens: int) -> tuple[Evidence | None, bool, int]:
    if remaining_tokens <= 0:
        return None, False, 0
    full_count = estimate_evidence_tokens(evidence)
    if full_count <= remaining_tokens:
        return evidence, False, full_count
    if not evidence.text:
        return None, False, full_count

    # The estimator charges text independently from the immutable metadata.
    metadata_tokens = full_count - estimate_text_tokens(evidence.text)
    text, _ = truncate_text_to_budget(evidence.text, max(remaining_tokens - metadata_tokens, 0))
    if not text.endswith(TRUNCATION_MARKER) or not text.removesuffix(TRUNCATION_MARKER).strip():
        return None, False, full_count
    return evidence.model_copy(update={"text": text}), True, metadata_tokens + estimate_text_tokens(text)


def _deduplicate_ids(
    candidates: Iterable[EvidenceCandidate], audits: list[dict[str, Any]],
) -> Iterable[EvidenceCandidate]:
    """Compare eligible occurrences within each subject and version before ranking."""
    groups: dict[str, list[EvidenceCandidate]] = defaultdict(list)
    for candidate in candidates:
        groups[candidate.evidence_id].append(candidate)
    for group in groups.values():
        if len(group) == 1:
            yield group[0]
            continue
        group.sort(key=_priority_key)
        first = group[0]
        best_key = _content_key(first.evidence)
        observations = {(_identity_scope(first.evidence), _version_scope(first.evidence)): best_key}
        for candidate in group[1:]:
            item = candidate.evidence
            scope = (_identity_scope(item), _version_scope(item))
            key = _content_key(item)
            if observations.setdefault(scope, key) != key:
                raise ValueError("inconsistent evidence for one identifier, subject and version")
            audits.append(_audit_entry(candidate, decision="discarded", reason="duplicate_evidence_id"))
            if key == best_key:
                first = _merge_candidate_provenance(first, candidate)
        yield first


class EvidenceSelector:
    """Rank, filter, deduplicate and budget evidence without I/O."""

    selection_version = "p3-evidence-selector-v3"

    def __init__(
        self,
        token_budget: TokenBudget | int = 2048,
        *,
        max_tokens: int | None = None,
        max_evidence: int = 24,
        minimum_direct_evidence: int = 1,
        minimum_evidence_count: int = 1,
        include_weak: bool = True,
        public_only: bool = False,
        remote: bool = False,
        allow_proprietary_text: bool = False,
        data_scope: Literal["local-full"] | None = None,
    ) -> None:
        if max_tokens is not None:
            if token_budget != 2048:
                raise ValueError("token_budget and max_tokens cannot both be configured")
            token_budget = max_tokens
        self.token_budget = token_budget if isinstance(token_budget, TokenBudget) else TokenBudget(token_budget)
        if type(max_evidence) is not int or max_evidence <= 0:
            raise ValueError("max_evidence must be a positive integer")
        if type(minimum_direct_evidence) is not int or minimum_direct_evidence < 0:
            raise ValueError("minimum_direct_evidence must be a non-negative integer")
        if type(minimum_evidence_count) is not int or minimum_evidence_count < 0:
            raise ValueError("minimum_evidence_count must be a non-negative integer")
        if data_scope not in {None, "local-full"}:
            raise ValueError("data_scope must be local-full or None")
        self.max_evidence = max_evidence
        self.minimum_direct_evidence = minimum_direct_evidence
        self.minimum_evidence_count = minimum_evidence_count
        self.include_weak = bool(include_weak)
        self.public_only = bool(public_only)
        self.remote = bool(remote)
        self.allow_proprietary_text = bool(allow_proprietary_text)
        self.data_scope = data_scope

    def requires_reselection(self, bundle: EvidenceBundle) -> bool:
        """An external ready flag does not authorize bypassing local limits."""
        if not bundle.is_generatable:
            return False
        items = bundle.evidence
        direct = sum(item.strength == "direct" for item in items)
        return (
            len(items) < self.minimum_evidence_count
            or direct < self.minimum_direct_evidence
            or (not self.include_weak and direct != len(items))
            or len(items) > self.max_evidence
            or sum(estimate_evidence_tokens(item) for item in items) > self.token_budget.max_tokens
        )

    def select(
        self,
        source: Any,
        *,
        build_id: str | None = None,
        max_tokens: int | None = None,
        token_budget: TokenBudget | int | None = None,
        max_evidence: int | None = None,
        minimum_direct_evidence: int | None = None,
        minimum_evidence_count: int | None = None,
        include_weak: bool | None = None,
        public_only: bool | None = None,
        remote: bool | None = None,
        allow_proprietary_text: bool | None = None,
        data_scope: Literal["local-full"] | None = None,
    ) -> EvidenceSelection:
        if token_budget is not None:
            if max_tokens is not None:
                raise ValueError("token_budget and max_tokens cannot both be supplied")
            max_tokens = token_budget.max_tokens if isinstance(token_budget, TokenBudget) else token_budget
        budget = self.token_budget if max_tokens is None else TokenBudget(max_tokens)
        evidence_limit = self.max_evidence if max_evidence is None else max_evidence
        direct_required = (
            self.minimum_direct_evidence
            if minimum_direct_evidence is None
            else minimum_direct_evidence
        )
        count_required = (
            self.minimum_evidence_count
            if minimum_evidence_count is None
            else minimum_evidence_count
        )
        weak_allowed = self.include_weak if include_weak is None else bool(include_weak)
        public_filter = self.public_only if public_only is None else bool(public_only)
        remote_filter = self.remote if remote is None else bool(remote)
        proprietary_allowed = (
            self.allow_proprietary_text
            if allow_proprietary_text is None
            else bool(allow_proprietary_text)
        )
        scope = self.data_scope if data_scope is None else data_scope
        if type(evidence_limit) is not int or evidence_limit <= 0:
            raise ValueError("max_evidence must be a positive integer")
        if type(direct_required) is not int or direct_required < 0:
            raise ValueError("minimum_direct_evidence must be a non-negative integer")
        if type(count_required) is not int or count_required < 0:
            raise ValueError("minimum_evidence_count must be a non-negative integer")
        if scope not in {None, "local-full"}:
            raise ValueError("data_scope must be local-full or None")
        if build_id is not None and not str(build_id).strip():
            raise ValueError("build_id must not be empty when provided")
        resolved_build_id = str(build_id).strip() if build_id is not None else None

        raw_values = tuple(_candidate_inputs(source))
        audits: list[dict[str, Any]] = []
        candidates: list[EvidenceCandidate] = []
        for index, (value, context) in enumerate(raw_values):
            if context.get("weak_result"):
                mapped = _as_mapping(value) or {}
                audits.append({
                    "evidence_id": mapped.get("evidence_id") or f"weak:{index}",
                    "decision": "discarded",
                    "reason": "weak_search_match",
                    "input_index": index,
                })
                continue
            try:
                candidate = _candidate_from_value(value, index=index, **context)
            except (TypeError, ValueError):
                mapped = _as_mapping(value) or {}
                candidate_id = str(
                    mapped.get("evidence_id")
                    or mapped.get("chunk_id")
                    or mapped.get("fact_id")
                    or mapped.get("stat_id")
                    or mapped.get("acquisition_id")
                    or mapped.get("relationship_id")
                    or f"invalid:{index}"
                )
                audits.append(
                    {
                        "evidence_id": candidate_id,
                        "decision": "discarded",
                        "reason": "invalid_evidence",
                        "input_index": index,
                    }
                )
                continue
            evidence = candidate.evidence
            if not candidate.configuration_matches:
                audits.append(_audit_entry(candidate, decision="discarded", reason="configuration_mismatch"))
                continue
            if (
                resolved_build_id is not None
                and evidence.build_id is not None
                and evidence.build_id != resolved_build_id
            ):
                audits.append(_audit_entry(candidate, decision="discarded", reason="build_mismatch"))
                continue
            if public_filter and not evidence.publicly_releasable:
                audits.append(_audit_entry(candidate, decision="discarded", reason="not_publicly_releasable"))
                continue
            if remote_filter and not proprietary_allowed and not evidence.publicly_releasable:
                audits.append(_audit_entry(candidate, decision="discarded", reason="remote_proprietary_text_disabled"))
                continue
            if not weak_allowed and evidence.strength != "direct":
                audits.append(_audit_entry(candidate, decision="discarded", reason="weak_evidence_excluded"))
                continue
            candidates.append(candidate)

        if public_filter or remote_filter:
            # Discarded rows have not passed visibility checks. Only disclose
            # their counts and reasons, with request-local placeholder IDs.
            audits = [
                {"evidence_id": f"omitted:{index}", "decision": "discarded", "reason": reason}
                for index, reason in enumerate(sorted(row["reason"] for row in audits), 1)
            ]

        ordered = sorted(_deduplicate_ids(candidates, audits), key=_priority_key)

        # Keep conflict groups in the diagnostic even when a later budget
        # decision omits one variant.  Exact duplicates are intentionally not
        # considered a conflict.
        conflict_members: dict[str, list[EvidenceCandidate]] = defaultdict(list)
        for candidate in ordered:
            group = _conflict_group_key(candidate)
            if group is not None:
                conflict_members[group].append(candidate)
        conflicts: dict[str, dict[str, Any]] = {}
        for group, members in sorted(conflict_members.items()):
            distinct = {}
            for member in members:
                distinct.setdefault(_content_key(member.evidence), member.evidence_id)
            if len(distinct) < 2:
                continue
            if not members[0].conflict_group_id and repeated_stat_observation(member.evidence for member in members):
                continue
            conflicts[group] = {
                "evidence_ids": list(distinct.values()),
                "selected_evidence_ids": [],
                "discarded_evidence_ids": [],
            }

        selected: list[Evidence] = []
        selected_content: set[tuple[Any, ...]] = set()
        selected_content_indexes: dict[tuple[Any, ...], int] = {}
        selected_tokens = 0
        truncated_count = 0
        selected_audits: list[dict[str, Any]] = []
        for candidate in ordered:
            evidence = candidate.evidence
            conflict_group = _conflict_group_key(candidate)
            content_key = _content_key(evidence)
            if content_key in selected_content:
                reason = "duplicate_content_same_identity_and_version"
                audits.append(_audit_entry(candidate, decision="discarded", reason=reason))
                selected_index = selected_content_indexes[content_key]
                primary = selected[selected_index]
                merged = _merge_evidence_provenance(primary, evidence)
                entry = selected_audits[selected_index]
                merged_tokens = estimate_evidence_tokens(merged)
                extra = merged_tokens - entry["token_count"]
                if extra <= budget.remaining(selected_tokens):
                    selected[selected_index] = merged
                    selected_tokens += extra
                    entry["token_count"] = merged_tokens
                else:
                    audits[-1]["provenance_omitted"] = "token_budget"
                    if primary.publicly_releasable and not merged.publicly_releasable:
                        selected[selected_index] = primary.model_copy(update={"publicly_releasable": False})
                if conflict_group in conflicts:
                    conflicts[conflict_group]["discarded_evidence_ids"].append(candidate.evidence_id)
                continue
            if len(selected) >= evidence_limit:
                audits.append(_audit_entry(candidate, decision="discarded", reason="max_evidence"))
                if conflict_group in conflicts:
                    conflicts[conflict_group]["discarded_evidence_ids"].append(candidate.evidence_id)
                continue
            remaining = budget.remaining(selected_tokens)
            fitted, truncated, token_count = _fit_evidence_to_budget(evidence, remaining)
            if fitted is None or token_count <= 0:
                reason = "token_budget"
                audits.append(_audit_entry(candidate, decision="discarded", reason=reason, token_count=token_count))
                if conflict_group in conflicts:
                    conflicts[conflict_group]["discarded_evidence_ids"].append(candidate.evidence_id)
                continue
            selected.append(fitted)
            # Record both the original and fitted keys.  Otherwise two
            # identical long fragments could evade deduplication because the
            # first one was shortened to fit the remaining budget.
            selected_content.add(content_key)
            fitted_key = _content_key(fitted)
            selected_content.add(fitted_key)
            selected_index = len(selected) - 1
            selected_content_indexes[content_key] = selected_index
            selected_content_indexes[fitted_key] = selected_index
            selected_tokens += token_count
            truncated_count += int(truncated)
            selected_entry = _audit_entry(
                candidate,
                decision="selected",
                reason="selected_by_priority",
                token_count=token_count,
                truncated=truncated,
            )
            selected_audits.append(selected_entry)
            if conflict_group in conflicts:
                conflicts[conflict_group]["selected_evidence_ids"].append(candidate.evidence_id)

        direct_count = sum(item.strength == "direct" for item in selected)
        partial_conflicts = {
            key for key, group in conflicts.items()
            if group["selected_evidence_ids"]
            and not set(group["evidence_ids"]).issubset(group["selected_evidence_ids"])
        }
        if not selected:
            status: SelectionStatus = "no_evidence"
            insufficient_reason = "no_eligible_evidence"
        elif len(selected) < count_required:
            status = "insufficient_evidence"
            insufficient_reason = "minimum_evidence_count_not_met"
        elif direct_count < direct_required:
            status = "insufficient_evidence"
            insufficient_reason = "minimum_direct_evidence_not_met"
        elif partial_conflicts:
            status = "insufficient_evidence"
            insufficient_reason = "incomplete_conflict"
        else:
            status = "ready"
            insufficient_reason = None

        usage = TokenUsage(
            max_tokens=budget.max_tokens,
            used_tokens=selected_tokens,
            selected_count=len(selected),
            truncated_count=truncated_count,
        )
        # ``selected_audits`` is separately sorted by final output order; the
        # full audit is sorted by evidence ID to make snapshots independent of
        # dictionary insertion order.
        all_audits = [*audits, *selected_audits]
        all_audits.sort(key=lambda item: (str(item.get("evidence_id", "")), str(item.get("decision", "")), str(item.get("reason", ""))))
        diagnostics: dict[str, Any] = {
            "selection_version": self.selection_version,
            "token_budget": usage.as_dict(),
            "candidate_count": len(raw_values),
            "eligible_candidate_count": len(candidates),
            "selected_count": len(selected),
            "discarded_count": len(audits),
            "deduplicated_evidence_count": sum(
                str(item.get("reason", "")).startswith("duplicate_") for item in audits
            ),
            "selected_source_ref_count": sum(len(item.source_refs) for item in selected),
            "selected_evidence_ids": [item.evidence_id for item in selected],
            "discarded_evidence_ids": sorted(
                str(item.get("evidence_id")) for item in audits if item.get("evidence_id") is not None
            ),
            "audit": all_audits,
            "selected_audit": selected_audits,
            "conflicts": conflicts,
            "filters": {
                "public_only": public_filter,
                "remote": remote_filter,
                "allow_proprietary_text": proprietary_allowed,
                "data_scope": scope,
                "build_id": resolved_build_id,
                "include_weak": weak_allowed,
                "fallback": "none",
            },
            "minimum_direct_evidence": direct_required,
            "minimum_evidence_count": count_required,
            "direct_evidence_count": direct_count,
            "status": status,
            "insufficient_reason": insufficient_reason,
            "estimator_version": TOKEN_ESTIMATOR_VERSION,
        }
        return EvidenceSelection(tuple(selected), status, diagnostics)



def select_evidence(source: Any, **kwargs: Any) -> EvidenceSelection:
    """Functional convenience wrapper around :class:`EvidenceSelector`."""

    return EvidenceSelector(**{
        key: kwargs.pop(key)
        for key in (
            "token_budget",
            "max_evidence",
            "minimum_direct_evidence",
            "minimum_evidence_count",
            "include_weak",
            "public_only",
            "remote",
            "allow_proprietary_text",
            "data_scope",
        )
        if key in kwargs
    }).select(source, **kwargs)


# Compatibility names for integrations that call the stage a bundle selector.
BundleSelection = EvidenceSelection
SelectedEvidence = EvidenceSelection


__all__ = [
    "BundleSelection",
    "EvidenceCandidate",
    "EvidenceSelection",
    "EvidenceSelector",
    "SelectedEvidence",
    "SelectionStatus",
    "coerce_evidence",
    "iter_evidence_candidates",
    "select_evidence",
]

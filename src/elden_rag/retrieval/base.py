"""Stable contracts shared by the independent P1 retrieval channels.

P1 deliberately keeps recall channels separate.  The classes in this module
describe a request and a candidate, but do not assign a cross-channel score or
perform intent routing.  A later orchestration layer can consume the channel
results without having to reinterpret their provenance.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import math
import unicodedata
from typing import Any, Literal, NamedTuple, Protocol

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.search_scope import ContentScope, StatContext, allowed_stat_contexts, content_scope_allows


Channel = Literal["exact", "structured", "bm25", "vector"]
MAX_CONDITION_TERMS = 30
MAX_CONDITION_BRANCHES = 128


def validate_condition_limits(automatic: Any, choices: Any, manual: Any) -> None:
    """Check both sides before expanding their Cartesian product or decoding a replay."""
    if not all(isinstance(items, (tuple, list)) for items in (automatic, choices, manual)):
        raise ValueError("条件分组格式不正确。")
    if max(1, len(automatic)) * max(1, len(choices)) > MAX_CONDITION_BRANCHES:
        raise ValueError("条件分组过多，请缩小本次搜索范围。")
    for groups in (automatic, choices):
        for group in groups:
            if not isinstance(group, (tuple, list)) or len(group) > MAX_CONDITION_TERMS:
                raise ValueError("分组内条件无效或过多，请检查输入。")
    # Only a spoken alternative can be a text-only clause.
    if len(manual) > MAX_CONDITION_TERMS or not all(choices):
        raise ValueError("请检查手动条件数量和空分组。")


def _valid_bound(value: Any) -> bool:
    # SQLite binds Python integers as signed 64-bit values. Never coerce a boolean or round an integer.
    return ((type(value) is int and -(1 << 63) <= value < 1 << 63)
            or (type(value) is float and math.isfinite(value)))


def validate_numeric_predicates(predicates: Iterable[NumericPredicate]) -> None:
    for item in predicates:
        if (not isinstance(item, NumericPredicate) or not _valid_bound(item.value)
                or (item.upper is not None and (item.operator != "between" or not _valid_bound(item.upper)))):
            raise ValueError("数值条件的字段或范围无效。")


def normalize_query(value: str) -> str:
    """Normalize user text using the same rules as the SQLite exact indexes."""

    if not isinstance(value, str):
        raise TypeError("query must be a string")
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@dataclass(frozen=True, slots=True)
class StructuredFilters:
    """Optional explicit constraints consumed by ``StructuredRetriever``.

    Text-only callers can leave every field empty.  The structured channel
    then searches names, locations, themes and numeric rows deterministically;
    explicit values take precedence over query-text inference.
    """

    theme: str | None = None
    subtype: str | None = None
    relation: str | None = None
    region: str | None = None
    location: str | None = None
    acquisition_type: str | None = None
    stat_field: str | None = None
    stat_min: float | None = None
    stat_max: float | None = None
    # Planner-only evidence scope, carried across coverage passes and never accepted as an input filter.
    _named_shared_weight: bool = field(default=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if any(bound is not None and not _valid_bound(bound) for bound in (self.stat_min, self.stat_max)):
            raise ValueError("手动数值范围无效。")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any] | None) -> "StructuredFilters":
        if value is None:
            return cls()
        allowed = {
            "theme",
            "subtype",
            "relation",
            "region",
            "location",
            "acquisition_type",
            "stat_field",
            "stat_min",
            "stat_max",
        }
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(f"unknown structured filter(s): {', '.join(sorted(unknown))}")
        return cls(**{key: value[key] for key in allowed if key in value})

    def values(self) -> tuple[tuple[str, Any], ...]:
        return tuple(
            (name, value)
            for name, value in (
                ("theme", self.theme),
                ("subtype", self.subtype),
                ("relation", self.relation),
                ("region", self.region),
                ("location", self.location),
                ("acquisition_type", self.acquisition_type),
                ("stat_field", self.stat_field),
                ("stat_min", self.stat_min),
                ("stat_max", self.stat_max),
            )
            if value is not None
        )


def numeric_bounds_allow(row: Mapping[str, Any], filters: StructuredFilters) -> bool:
    if filters.stat_min is None and filters.stat_max is None:
        return True
    root, separator, child = str(filters.stat_field or "").partition(".")
    value = row.get(root)
    if separator:
        value = value.get(child) if isinstance(value, Mapping) else None
    return (type(value) in {int, float} and math.isfinite(value)
            and (filters.stat_min is None or value >= filters.stat_min)
            and (filters.stat_max is None or value <= filters.stat_max))


class VerifiedPlace(NamedTuple):
    """An exact local title. With no proven role it can only suggest related articles."""

    title: str
    role: str | None


@dataclass(frozen=True, slots=True)
class SearchRequest:
    """A channel-neutral, JSON-friendly retrieval request.

    ``stat_context`` is intentionally explicit.  ``any`` means that a channel
    which is not looking at numeric rows may ignore context; structured stats
    use the safe ``shared/pve`` allow-list for ``any`` and ``default_pve``.
    """

    query: str
    entity_types: tuple[str, ...] = ()
    content_scope: ContentScope = "all"
    stat_context: StatContext = "any"
    limit: int = 20
    require_all_terms: bool = False
    filters: StructuredFilters = field(default_factory=StructuredFilters)
    # ``limit`` remains the per-channel fetch budget used by P1-T8.  The
    # display layer uses the independent per-group budget required by IF-002.
    limit_per_group: int = 10
    cursor: str | None = None
    # None means unrestricted; an empty set is an explicitly empty range.
    # Resolved server-side from catalogue facts, never accepted as client IDs.
    allowed_entity_ids: frozenset[str] | None = None
    numeric_conditions: tuple[NumericPredicate, ...] = ()
    condition_branches: tuple[tuple[NumericPredicate, ...], ...] = ()
    automatic_conditions: bool = True
    ignored_conditions: tuple[str, ...] = ()
    semantic_queries: tuple[str, ...] = ()
    scope_binding: str | None = None
    retain_results: bool = False
    manual_weapon_types: tuple[int, ...] = ()
    catalog_regions: tuple[str, ...] = ()
    catalog_acquisition_types: tuple[str, ...] = ()
    # Projection only. Changing the response view preserves the same result cursor.
    include_configuration_sources: bool = True
    manual_armor_slots: tuple[str, ...] = ()
    supports_content_scope: bool = True
    verified_place: VerifiedPlace | None = None
    allow_local_descriptions: bool = True
    # Internal mount permission. Never accepted in a player request body.
    allow_original_topics: bool = False

    def __post_init__(self) -> None:
        normalized = normalize_query(self.query)
        if not normalized:
            raise ValueError("query must not be empty")
        object.__setattr__(self, "query", normalized)
        types: Iterable[str]
        if self.entity_types is None:
            types = ()
        elif isinstance(self.entity_types, str):
            types = (self.entity_types,)
        else:
            types = self.entity_types
        normalized_types = tuple(sorted({str(value).strip() for value in types if str(value).strip()}))
        object.__setattr__(self, "entity_types", normalized_types)
        if self.allowed_entity_ids is not None:
            object.__setattr__(self, "allowed_entity_ids", frozenset(self.allowed_entity_ids))
        if self.numeric_conditions != () or self.condition_branches != ():
            validate_condition_limits((), self.condition_branches, self.numeric_conditions)
            manual = tuple(self.numeric_conditions)
            branches = tuple(tuple(group) for group in self.condition_branches)
            validate_numeric_predicates(manual)
            for group in branches:
                validate_numeric_predicates(group)
            object.__setattr__(self, "numeric_conditions", manual)
            object.__setattr__(self, "condition_branches", branches)
        if self.content_scope not in {"all", "base", "dlc"}:
            raise ValueError("content_scope must be all, base, or dlc")
        if self.stat_context not in {"any", "default_pve", "shared", "pve", "pvp"}:
            raise ValueError("unsupported stat_context")
        if type(self.limit) is not int or not 1 <= self.limit <= 10000:
            raise ValueError("limit must be an integer between 1 and 10000")
        if type(self.limit_per_group) is not int or not 1 <= self.limit_per_group <= 10000:
            raise ValueError("limit_per_group must be an integer between 1 and 10000")
        if not isinstance(self.require_all_terms, bool):
            raise TypeError("require_all_terms must be boolean")
        if not isinstance(self.automatic_conditions, bool):
            raise TypeError("automatic_conditions must be boolean")
        if not isinstance(self.supports_content_scope, bool):
            raise TypeError("supports_content_scope must be boolean")
        if not isinstance(self.allow_original_topics, bool):
            raise TypeError("allow_original_topics must be boolean")
        for name in ("allow_local_descriptions", "include_configuration_sources", "retain_results"):
            if type(getattr(self, name)) is not bool:
                raise TypeError(f"{name} must be boolean")
        if self.cursor is not None and (not isinstance(self.cursor, str) or not self.cursor.strip()):
            raise ValueError("cursor must be a non-empty string when provided")
        if isinstance(self.filters, Mapping):
            object.__setattr__(self, "filters", StructuredFilters.from_mapping(self.filters))
        elif not isinstance(self.filters, StructuredFilters):
            raise TypeError("filters must be StructuredFilters or a mapping")

    @property
    def normalized_query(self) -> str:
        return self.query


def available_record(record: Mapping[str, Any], *, public_only: bool = False) -> bool:
    """Check explicit source restrictions before projection discards their fields."""
    if (record.get("withdrawn", False) is not False or record.get("revoked", False) is not False
            or record.get("reviewed", True) is not True or record.get("availability", "available") != "available"):
        return False
    if public_only and (record.get("display_allowed", True) is not True
                        or record.get("publicly_releasable", True) is not True
                        or record.get("visibility", "public") not in ("public", "public_only")
                        or record.get("usage_restrictions") not in (None, "public", "public_only")):
        return False
    if "uses" not in record:
        return True
    uses = record["uses"]
    return (isinstance(uses, (tuple, list)) and ("display" if public_only else "local") in uses
            and (not public_only or record.get("reviewed") is True))


def current_reader(reader: Any) -> bool:
    if getattr(reader, "_closed", False):
        return False
    manifest = getattr(reader, "manifest", None)
    if manifest is None:
        return True
    build = getattr(reader, "build_id", None)
    return (isinstance(manifest, Mapping) and available_record(manifest, public_only=getattr(reader, "public_only", False))
            and manifest.get("active_build_id", build) == build and manifest.get("build_id", build) == build)


def current_record(reader: Any, row: Any, owner: str | None = None) -> bool:
    """Validate raw reader rows and source declarations, including SQLite visibility bits."""
    if not isinstance(row, Mapping):
        return False
    public = getattr(reader, "public_only", False) is True
    build = getattr(reader, "build_id", None)
    if public and type(row.get("publicly_releasable")) is int and row["publicly_releasable"] == 1:
        row = {**row, "publicly_releasable": True}

    def valid(record: Mapping[str, Any]) -> bool:
        if public and record is not row and "usage_restrictions" in record:
            legacy = getattr(reader, "legacy_public_source", None)
            if callable(legacy) and legacy(record) is True:
                record = {**record, "usage_restrictions": "public"}
        return (
            available_record(record, public_only=public)
            and record.get("build_id", build) == build
            and (owner is None or all(record.get(key) in (None, owner)
                                      for key in ("entity_id", "member_id", "owner_entity_id")))
        )

    if not valid(row):
        return False
    for key in ("sources", "source_refs"):
        refs = row.get(key)
        if refs is not None and (not isinstance(refs, (tuple, list))
                                 or not all(isinstance(ref, Mapping) and valid(ref) for ref in refs)):
            return False
    return True


def shared_game_search(request: SearchRequest, reader: object) -> bool:
    """A public query using a game index that also contains local passages."""
    public_only = getattr(reader, "public_only", False) is True
    return (
        (not request.allow_local_descriptions or public_only)
        and not getattr(reader, "is_mod_guide", False)
        and not (public_only and getattr(reader, "verified_public_release", False) is True)
    )


@dataclass(frozen=True, slots=True)
class Candidate:
    """One explainable entity candidate emitted by exactly one channel."""

    entity_id: str
    channel: Channel
    matched_fields: tuple[str, ...]
    raw_score: float
    evidence_ids: tuple[str, ...]
    build_id: str
    reasons: tuple[str, ...] = ()
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.entity_id:
            raise ValueError("candidate entity_id must be non-empty")
        if self.channel not in {"exact", "structured", "bm25", "vector"}:
            raise ValueError(f"unsupported candidate channel: {self.channel}")
        if not math.isfinite(float(self.raw_score)):
            raise ValueError("candidate raw_score must be finite")
        if not self.build_id:
            raise ValueError("candidate build_id must be non-empty")
        object.__setattr__(self, "matched_fields", tuple(dict.fromkeys(self.matched_fields)))
        object.__setattr__(self, "evidence_ids", tuple(dict.fromkeys(self.evidence_ids)))
        object.__setattr__(self, "reasons", tuple(dict.fromkeys(self.reasons)))
        object.__setattr__(self, "diagnostics", dict(self.diagnostics))

    @property
    def score(self) -> float:
        """Channel-local score; no cross-channel comparison is implied."""

        return float(self.raw_score)


class Retriever(Protocol):
    """Protocol implemented by the exact, structured and BM25 channels."""

    channel: Channel

    def retrieve(self, request: SearchRequest | str, **kwargs: Any) -> tuple[Candidate, ...]:
        """Return deterministic candidates without calling another channel."""


def coerce_request(request: SearchRequest | str, **kwargs: Any) -> SearchRequest:
    """Allow concise ``retrieve("黑刀", limit=5)`` calls in scripts/tests."""

    if isinstance(request, SearchRequest):
        if kwargs:
            raise TypeError("keyword options cannot accompany a SearchRequest")
        return request
    if not isinstance(request, str):
        raise TypeError("request must be SearchRequest or string")
    return SearchRequest(request, **kwargs)


def collect_channel_results(
    request: SearchRequest | str,
    retrievers: Sequence[Retriever],
    **kwargs: Any,
) -> dict[Channel, tuple[Candidate, ...]]:
    """Run channels independently and retain their diagnostics separately."""

    normalized = coerce_request(request, **kwargs)
    results: dict[Channel, tuple[Candidate, ...]] = {}
    for retriever in retrievers:
        if retriever.channel in results:
            raise ValueError(f"duplicate retriever channel: {retriever.channel}")
        results[retriever.channel] = retriever.retrieve(normalized)
    return results


__all__ = [
    "Candidate",
    "Channel",
    "ContentScope",
    "Retriever",
    "SearchRequest",
    "StatContext",
    "StructuredFilters",
    "allowed_stat_contexts",
    "coerce_request",
    "collect_channel_results",
    "content_scope_allows",
    "normalize_query",
]

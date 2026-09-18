"""Deterministic cross-channel candidate fusion for the P1 search path.

The exact, structured and BM25 retrievers deliberately expose channel-local
scores.  This module is the only place where those candidates are combined.
It uses ordered features (exact identity and full-term coverage first) and a
stable entity-ID tie breaker instead of treating raw channel scores as
comparable numbers.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import math
from typing import Any, Literal
import unicodedata
from pathlib import Path

from elden_rag.retrieval.base import Candidate, Channel
from elden_rag.retrieval.ranking import RankingConfig, load_ranking_config


RelationLayer = Literal["none", "direct", "cooccurrence", "weak"]


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(str(value) for value in values if str(value)))


def _normalise_text(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def _as_candidate(value: Candidate | "FusedCandidate") -> Candidate | "FusedCandidate":
    if not isinstance(value, (Candidate, FusedCandidate)):
        raise TypeError("fusion input must contain Candidate values")
    return value


def _flatten_candidates(
    channel_results: Mapping[str | Channel, Iterable[Candidate]] | Iterable[Candidate],
) -> tuple[Candidate, ...]:
    if isinstance(channel_results, Mapping):
        values: list[Candidate] = []
        for channel in sorted(channel_results, key=str):
            for candidate in channel_results[channel]:
                candidate = _as_candidate(candidate)  # type: ignore[assignment]
                if not isinstance(candidate, Candidate):
                    raise TypeError("channel result mappings must contain raw Candidate values")
                values.append(candidate)
        return tuple(values)
    values = tuple(channel_results)
    for candidate in values:
        if not isinstance(candidate, Candidate):
            raise TypeError("fusion input must contain Candidate values")
    return values


def _diagnostic(candidate: Candidate, *names: str, default: Any = None) -> Any:
    for name in names:
        if name in candidate.diagnostics:
            return candidate.diagnostics[name]
    return default


def relation_layer(candidate: Candidate, *, relationship_enabled: bool) -> RelationLayer:
    """Classify relation evidence without inventing a formal relationship.

    Formal relation records are expected to mark their layer in diagnostics.
    Text/FTS co-occurrence is only promoted for an explicit relationship
    request; otherwise it remains weak and is never allowed to outrank a
    normal entity result.
    """

    explicit = _diagnostic(candidate, "relation_layer", "relationship_layer")
    if explicit is not None:
        value = str(explicit).casefold()
        if value in {"direct", "confirmed", "formal"}:
            return "direct" if relationship_enabled else "weak"
        if value in {"cooccurrence", "co-occurrence", "共现", "text_cooccurrence"}:
            return "cooccurrence" if relationship_enabled else "weak"
        if value in {"weak", "semantic", "inferred", "inference"}:
            return "weak"
    if _diagnostic(candidate, "relationship_ids", "confirmed_relationship_ids", default=()):
        return "direct" if relationship_enabled else "weak"
    if _diagnostic(candidate, "cooccurrence", "text_cooccurrence", default=False):
        return "cooccurrence" if relationship_enabled else "weak"
    text = " ".join(
        (
            *(str(value) for value in candidate.matched_fields),
            *(str(value) for value in candidate.reasons),
        )
    ).casefold()
    if any(token in text for token in ("cooccurrence", "co-occurrence", "共现", "text_mention")):
        return "cooccurrence" if relationship_enabled else "weak"
    if any(token in text for token in ("direct_relation", "confirmed_relation", "正式关系", "直接关系")):
        return "direct" if relationship_enabled else "weak"
    if _diagnostic(candidate, "weak", "weak_relation", default=False):
        return "weak"
    return "none"


def _matched_terms(candidate: Candidate) -> tuple[str, ...]:
    values = _diagnostic(candidate, "matched_terms", "matched_query_terms", default=())
    if isinstance(values, str):
        values = (values,)
    if not isinstance(values, Iterable):
        return ()
    return _unique(_normalise_text(value) for value in values)


def _term_features(candidate: Candidate, query_terms: Sequence[str]) -> tuple[bool, float, tuple[str, ...]]:
    terms = _unique(_normalise_text(term) for term in query_terms)
    matched = _matched_terms(candidate)
    if not terms:
        explicit_coverage = _diagnostic(candidate, "term_coverage", "coverage")
        try:
            coverage = max(0.0, min(1.0, float(explicit_coverage))) if explicit_coverage is not None else 0.0
        except (TypeError, ValueError):
            coverage = 0.0
        return bool(_diagnostic(candidate, "all_terms", default=False)), coverage, matched
    matched_set = set(matched)
    coverage = len(matched_set.intersection(terms)) / len(terms)
    explicit_all = bool(_diagnostic(candidate, "all_terms", default=False))
    return explicit_all or coverage == 1.0, coverage, matched


def _exact_match(candidate: Candidate, query: str | None) -> bool:
    if candidate.channel != "exact":
        return False
    if not query:
        return True
    normalized = _normalise_text(query)
    values = _diagnostic(candidate, "matched_values", default=())
    if isinstance(values, str):
        values = (values,)
    if isinstance(values, Iterable) and any(_normalise_text(value) == normalized for value in values):
        return True
    # ExactRetriever only emits candidates after an equality lookup.  This
    # fallback keeps manually constructed Candidates useful in tests while
    # still requiring the exact channel.
    return not values


def _channel_priority(channels: Sequence[str]) -> int:
    order = {"exact": 3, "structured": 2, "bm25": 1}
    return max((order.get(channel, 0) for channel in channels), default=0)


def candidate_name_match_priority(candidate: Candidate) -> int:
    """Return the fixed P3 name/body priority for one raw candidate."""

    if candidate.diagnostics.get("hit_channel") == "fuzzy":
        return 2
    primary_kind = str(candidate.diagnostics.get("primary_name_match_kind") or "")
    primary_alias_type = str(candidate.diagnostics.get("primary_alias_type") or "")
    if candidate.channel == "exact" and primary_kind:
        if primary_alias_type in {"name_zh", "name_en"}:
            return 5 if primary_kind == "exact" else 4
        return 3
    kinds = tuple(str(value) for value in candidate.diagnostics.get("name_match_kinds", ()))
    alias_types = tuple(str(value) for value in candidate.diagnostics.get("alias_types", ()))
    official = any(value in {"name_zh", "name_en"} for value in alias_types)
    if candidate.channel == "exact":
        if not kinds and not alias_types:
            return 5
        if official and "exact" in kinds:
            return 5
        if official and any(value in {"prefix", "contains"} for value in kinds):
            return 4
        if "exact" in kinds or alias_types:
            return 3
    relation_hint = str(
        candidate.diagnostics.get("relation_layer")
        or candidate.diagnostics.get("relationship_layer")
        or ""
    ).casefold()
    if candidate.channel == "bm25" and relation_hint not in {
        "direct",
        "confirmed",
        "formal",
        "cooccurrence",
        "weak",
        "semantic",
        "inferred",
        "inference",
    }:
        return 1
    return 0


@dataclass(frozen=True, slots=True)
class CandidateFeatures:
    """Inspectable, deterministic features used by the fusion sorter."""

    exact_match: bool
    all_terms: bool
    term_coverage: float
    relation_layer: RelationLayer
    channel_priority: int
    channel_diversity: int
    evidence_count: int
    normalized_score: float
    matched_terms: tuple[str, ...] = ()
    name_match_priority: int = 0

    @property
    def direct_relation(self) -> bool:
        return self.relation_layer == "direct"

    @property
    def cooccurrence_relation(self) -> bool:
        return self.relation_layer == "cooccurrence"

    @property
    def weak_relation(self) -> bool:
        return self.relation_layer == "weak"

    def as_dict(self) -> dict[str, Any]:
        return {
            "exact_match": self.exact_match,
            "all_terms": self.all_terms,
            "term_coverage": self.term_coverage,
            "relation_layer": self.relation_layer,
            "direct_relation": self.direct_relation,
            "cooccurrence_relation": self.cooccurrence_relation,
            "weak_relation": self.weak_relation,
            "channel_priority": self.channel_priority,
            "channel_diversity": self.channel_diversity,
            "evidence_count": self.evidence_count,
            "normalized_score": self.normalized_score,
            "matched_terms": list(self.matched_terms),
            "name_match_priority": self.name_match_priority,
        }


@dataclass(frozen=True, slots=True)
class FusedCandidate:
    """One entity after cross-channel fusion, before display folding."""

    entity_id: str
    build_id: str
    score: float
    channels: tuple[str, ...]
    matched_fields: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    reasons: tuple[str, ...] = ()
    diagnostics: Mapping[str, Any] = field(default_factory=dict)
    features: CandidateFeatures = field(
        default_factory=lambda: CandidateFeatures(False, False, 0.0, "none", 0, 0, 0, 0.0)
    )

    def __post_init__(self) -> None:
        if not self.entity_id or not self.build_id:
            raise ValueError("fused candidate requires entity_id and build_id")
        if not math.isfinite(float(self.score)):
            raise ValueError("fused candidate score must be finite")
        object.__setattr__(self, "channels", tuple(dict.fromkeys(str(value) for value in self.channels)))
        object.__setattr__(self, "matched_fields", _unique(self.matched_fields))
        object.__setattr__(self, "evidence_ids", _unique(self.evidence_ids))
        object.__setattr__(self, "reasons", _unique(self.reasons))
        object.__setattr__(self, "diagnostics", dict(self.diagnostics))

    @property
    def raw_score(self) -> float:
        """Compatibility alias; ``score`` is now the cross-channel score."""

        return self.score

    @property
    def relation_layer(self) -> RelationLayer:
        return self.features.relation_layer

    @property
    def sort_key(self) -> tuple[Any, ...]:
        return candidate_sort_key(self)

    @property
    def entity_type(self) -> str:
        return str(self.diagnostics.get("entity_type") or "unknown")


@dataclass(frozen=True, slots=True)
class FusionResult:
    """Main and weak result partitions plus stable category counts."""

    candidates: tuple[FusedCandidate, ...]
    weak_candidates: tuple[FusedCandidate, ...]
    build_id: str | None
    query: str | None = None
    query_terms: tuple[str, ...] = ()
    relationship_enabled: bool = False

    @property
    def all_candidates(self) -> tuple[FusedCandidate, ...]:
        return self.candidates + self.weak_candidates

    @property
    def total(self) -> int:
        return len(self.candidates)

    @property
    def total_weak(self) -> int:
        return len(self.weak_candidates)

    @property
    def main_candidates(self) -> tuple[FusedCandidate, ...]:
        return self.candidates

    @property
    def weak(self) -> tuple[FusedCandidate, ...]:
        return self.weak_candidates

    @property
    def total_by_group(self) -> dict[str, int]:
        return {group: len(values) for group, values in self.grouped().items()}

    def grouped(self, *, include_weak: bool = False) -> dict[str, tuple[FusedCandidate, ...]]:
        groups: dict[str, list[FusedCandidate]] = defaultdict(list)
        values = self.all_candidates if include_weak else self.candidates
        for candidate in values:
            groups[candidate.entity_type].append(candidate)
        return {key: tuple(groups[key]) for key in sorted(groups)}

    def as_dict(self) -> dict[str, Any]:
        return {
            "build_id": self.build_id,
            "query": self.query,
            "query_terms": list(self.query_terms),
            "relationship_enabled": self.relationship_enabled,
            "total": self.total,
            "total_weak": self.total_weak,
            "groups": {
                group: [candidate.entity_id for candidate in values]
                for group, values in self.grouped().items()
            },
            "weak_entity_ids": [candidate.entity_id for candidate in self.weak_candidates],
        }


def _sort_key(candidate: FusedCandidate) -> tuple[Any, ...]:
    features = candidate.features
    # Boolean fields are negated so the tuple is ascending but the strongest
    # candidate always comes first.  Entity ID is the final total tie-breaker.
    return (
        -features.name_match_priority,
        -int(features.exact_match),
        -int(features.all_terms),
        -int(features.direct_relation),
        -int(features.cooccurrence_relation),
        -features.channel_priority,
        -features.channel_diversity,
        -features.term_coverage,
        -features.normalized_score,
        -features.evidence_count,
        candidate.entity_id,
    )


def candidate_sort_key(candidate: FusedCandidate) -> tuple[Any, ...]:
    """Expose the final deterministic key for diagnostics and pagination."""

    return _sort_key(candidate)


def _build_fused_candidate(
    entity_id: str,
    candidates: Sequence[Candidate],
    *,
    query: str | None,
    query_terms: Sequence[str],
    relationship_enabled: bool,
    ranking: RankingConfig,
) -> FusedCandidate:
    channels = tuple(
        sorted(
            {candidate.channel for candidate in candidates},
            key=lambda channel: (-_channel_priority((channel,)), channel),
        )
    )
    fields = tuple(sorted({field for candidate in candidates for field in candidate.matched_fields}))
    # Producer order is meaningful: exact/name retrieval puts entity-owned
    # descriptions before incidental mentions.  Sorting opaque hashes here
    # used to erase that signal and made a result such as “大剑” cite an
    # unrelated greatsword merely because its evidence ID sorted first.
    evidence_ids = tuple(
        dict.fromkeys(
            evidence
            for candidate in candidates
            for evidence in candidate.evidence_ids
        )
    )
    priority_ordered = tuple(
        sorted(
            candidates,
            key=lambda item: (
                -candidate_name_match_priority(item),
                -_channel_priority((item.channel,)),
                -item.raw_score,
                item.entity_id,
            ),
        )
    )
    reasons = tuple(
        dict.fromkeys(reason for candidate in priority_ordered for reason in candidate.reasons)
    )
    diagnostics: dict[str, Any] = {
        "channel_diagnostics": {},
        "channel_scores": {},
        "entity_type": next(
            (
                str(candidate.diagnostics["entity_type"])
                for candidate in candidates
                if candidate.diagnostics.get("entity_type")
            ),
            "unknown",
        ),
    }
    channel_diagnostics: dict[str, Any] = {}
    channel_scores: dict[str, Any] = {}
    for candidate in candidates:
        previous = channel_diagnostics.get(candidate.channel)
        current = dict(candidate.diagnostics)
        if previous is None:
            channel_diagnostics[candidate.channel] = current
        elif isinstance(previous, list):
            channel_diagnostics[candidate.channel] = [*previous, current]
        else:
            channel_diagnostics[candidate.channel] = [previous, current]
        previous_score = channel_scores.get(candidate.channel)
        channel_scores[candidate.channel] = (
            float(candidate.raw_score)
            if previous_score is None
            else max(float(previous_score), float(candidate.raw_score))
        )
    diagnostics["channel_diagnostics"] = channel_diagnostics
    diagnostics["channel_scores"] = channel_scores
    for metadata_key in (
        "name_zh",
        "name_en",
        "game_id",
        "identity_id",
        "form_id",
        "identity_primary",
        "is_dlc",
        "fold_key",
        "relationship_ids",
        "required_relationship_ids",
        "relation_endpoints",
        "confirmed_relation",
        "admission_class",
        "admission_reason",
    ):
        value = next(
            (candidate.diagnostics.get(metadata_key) for candidate in candidates if metadata_key in candidate.diagnostics),
            None,
        )
        if value is not None:
            diagnostics[metadata_key] = value
    matched_terms = tuple(sorted({term for candidate in candidates for term in _matched_terms(candidate)}))
    all_terms, coverage, _ = _term_features(
        Candidate(
            entity_id=entity_id,
            channel=candidates[0].channel,
            matched_fields=fields,
            raw_score=max(candidate.raw_score for candidate in candidates),
            evidence_ids=evidence_ids,
            build_id=candidates[0].build_id,
            diagnostics={"matched_terms": matched_terms},
        ),
        query_terms,
    )
    # Preserve a channel's explicit all-terms diagnostic even when the
    # aggregate set was already normalized.
    all_terms = all_terms or any(bool(candidate.diagnostics.get("all_terms")) for candidate in candidates)
    exact = any(_exact_match(candidate, query) for candidate in candidates)
    layers = [relation_layer(candidate, relationship_enabled=relationship_enabled) for candidate in candidates]
    if "direct" in layers:
        layer: RelationLayer = "direct"
    elif "cooccurrence" in layers:
        layer = "cooccurrence"
    elif "weak" in layers:
        layer = "weak"
    else:
        layer = "none"
    channel_raw = max((float(candidate.raw_score) for candidate in candidates), default=0.0)
    # A bounded channel-local contribution makes a manually supplied score
    # useful without allowing BM25's scale to dominate exact identity.
    normalized_score = channel_raw / (1.0 + abs(channel_raw))
    features = CandidateFeatures(
        exact_match=exact,
        all_terms=all_terms,
        term_coverage=max(0.0, min(1.0, coverage)),
        relation_layer=layer,
        channel_priority=_channel_priority(channels),
        channel_diversity=len(channels),
        evidence_count=len(evidence_ids),
        normalized_score=normalized_score,
        matched_terms=matched_terms,
        name_match_priority=max(
            (candidate_name_match_priority(candidate) for candidate in candidates),
            default=0,
        ),
    )
    score = (
        ranking.fusion_weight("exact_match", 1000.0) * int(exact)
        + ranking.fusion_weight("all_terms", 900.0) * int(all_terms)
        + ranking.fusion_weight("direct_relation", 300.0) * int(layer == "direct")
        + ranking.fusion_weight("cooccurrence_relation", 100.0) * int(layer == "cooccurrence")
        + ranking.fusion_weight("channel_diversity", 20.0) * len(channels)
        + ranking.fusion_weight("term_coverage", 10.0) * coverage
        + ranking.fusion_weight("evidence_count", 0.1) * len(evidence_ids)
        + normalized_score
    )
    diagnostics.update(
        {
            "fusion_features": features.as_dict(),
            "fusion_score": score,
            "matched_terms": matched_terms,
            "all_terms": all_terms,
            "term_coverage": coverage,
            "relation_layer": layer,
            "primary_hit_channel": (
                "fuzzy"
                if features.name_match_priority == 2
                else next(
                    (
                        str(candidate.diagnostics.get("hit_channel") or candidate.channel)
                        for candidate in priority_ordered
                    ),
                    "unknown",
                )
            ),
            "ranking_config_version": ranking.config_version,
            "ranking_config_sha256": ranking.sha256,
        }
    )
    return FusedCandidate(
        entity_id=entity_id,
        build_id=candidates[0].build_id,
        score=score,
        channels=channels,
        matched_fields=fields,
        evidence_ids=evidence_ids,
        reasons=reasons,
        diagnostics=diagnostics,
        features=features,
    )


def fuse_candidates(
    channel_results: Mapping[str | Channel, Iterable[Candidate]] | Iterable[Candidate],
    *,
    query: str | None = None,
    query_terms: Sequence[str] = (),
    relationship_enabled: bool = False,
    ranking: RankingConfig | None = None,
    ranking_config_path: str | None = None,
    build_id: str | None = None,
) -> FusionResult:
    """Merge independent channel candidates and split weak relations.

    Candidates from different builds are rejected rather than silently mixed.
    The input order has no effect on the output order.
    """

    values = _flatten_candidates(channel_results)
    if not values:
        return FusionResult(
            (),
            (),
            build_id,
            query,
            tuple(_normalise_text(term) for term in query_terms),
            relationship_enabled,
        )
    if not query_terms:
        inferred: list[str] = []
        for candidate in values:
            raw_terms = candidate.diagnostics.get("query_terms", ())
            if isinstance(raw_terms, str):
                raw_terms = (raw_terms,)
            if isinstance(raw_terms, Iterable):
                inferred.extend(str(term) for term in raw_terms)
        query_terms = _unique(_normalise_text(term) for term in inferred)
    builds = {candidate.build_id for candidate in values}
    if build_id is not None and builds != {build_id}:
        raise ValueError("candidate build IDs do not match the requested build")
    if len(builds) != 1:
        raise ValueError("cannot fuse candidates from different builds")
    selected_build = next(iter(builds))
    ranking = ranking or load_ranking_config(
        ranking_config_path or Path(__file__).resolve().parents[3] / "config" / "rag" / "ranking.toml"
    )
    grouped: dict[str, list[Candidate]] = defaultdict(list)
    for candidate in values:
        grouped[candidate.entity_id].append(candidate)
    fused = [
        _build_fused_candidate(
            entity_id,
            tuple(sorted(group, key=lambda item: (item.channel, -item.raw_score, item.entity_id))),
            query=query,
            query_terms=query_terms,
            relationship_enabled=relationship_enabled,
            ranking=ranking,
        )
        for entity_id, group in grouped.items()
    ]
    fused.sort(key=_sort_key)
    main = tuple(candidate for candidate in fused if not candidate.features.weak_relation)
    weak = tuple(candidate for candidate in fused if candidate.features.weak_relation)
    return FusionResult(
        candidates=main,
        weak_candidates=weak,
        build_id=selected_build,
        query=query,
        query_terms=_unique(_normalise_text(term) for term in query_terms),
        relationship_enabled=relationship_enabled,
    )


def merge_candidates(*args: Any, **kwargs: Any) -> FusionResult:
    """Compatibility alias for callers that call this stage ``merge``."""

    return fuse_candidates(*args, **kwargs)


def fuse(*args: Any, **kwargs: Any) -> FusionResult:
    return fuse_candidates(*args, **kwargs)


def rank_candidates(candidates: Iterable[FusedCandidate]) -> tuple[FusedCandidate, ...]:
    """Sort already-fused candidates with the published deterministic key."""

    return tuple(sorted(tuple(candidates), key=_sort_key))


CandidateFusion = FusionResult
CandidateMerger = FusionResult


__all__ = [
    "CandidateFeatures",
    "CandidateFusion",
    "CandidateMerger",
    "FusedCandidate",
    "FusionResult",
    "RelationLayer",
    "candidate_sort_key",
    "fuse",
    "fuse_candidates",
    "merge_candidates",
    "rank_candidates",
    "relation_layer",
]

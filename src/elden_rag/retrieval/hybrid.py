"""Deterministic, optional rank-only Hybrid fusion for P2-T4.

P1 channel scores are deliberately not comparable.  This module therefore
fuses ranked candidate lists with Reciprocal Rank Fusion (RRF), keeps the
channel-local diagnostics intact, and exposes a small weighted-RRF probe for
the registered P2-T4 comparison.  It does not load a model or a vector store;
those remain owned by the independent vector retriever.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
import hashlib
import math
from pathlib import Path
import tomllib
from typing import Any, Literal

from elden_rag.retrieval.base import Candidate, Channel
from elden_rag.retrieval.fusion import (
    CandidateFeatures,
    FusedCandidate,
    FusionResult,
    candidate_name_match_priority,
    fuse_candidates,
    relation_layer,
)


HybridMode = Literal["rrf", "weighted_rrf"]
HybridAdmissionMode = Literal[
    "rrf",
    "protected_incremental",
    "hard_anchor_competitive",
    "hard_anchor_rrf",
]
_CHANNEL_ORDER = {"exact": 0, "structured": 1, "bm25": 2, "vector": 3}
_ALLOWED_CHANNELS = frozenset(_CHANNEL_ORDER)


class HybridConfigError(ValueError):
    """Raised when the optional Hybrid configuration is invalid."""


@dataclass(frozen=True, slots=True)
class HybridConfig:
    """Versioned runtime parameters for one reproducible Hybrid run."""

    schema_version: int
    config_version: str
    enabled: bool
    mode: HybridMode
    rrf_k: int
    fetch_k: int
    vector_search_k: int
    output_k: int
    channel_weights: tuple[tuple[str, float], ...]
    vector_intents: tuple[str, ...]
    skip_empty: bool
    skip_ambiguous: bool
    path: Path
    sha256: str
    protected_channels: tuple[str, ...] = ("exact", "structured", "bm25")
    backend: str = "legacy_rrf"
    admission_mode: HybridAdmissionMode = "rrf"
    evidence_hydration: bool = False
    # Detailed P2.4 stage timings are opt-in.  Keeping the switch on the
    # versioned experiment config lets evaluators enable diagnostics without
    # changing the public request/response contract or the formal P1 profile.
    stage_timing: bool = False
    # P2.5 location repair deliberately retrieves the semantic Top-K without
    # applying the requested entity type, then applies that type to the
    # returned payload records.  The default stays disabled so frozen P2.1-
    # P2.4 configurations retain their original filter-before-search behavior.
    location_entity_type_post_filter: bool = False
    # Only the P2.5 repair profile may infer a confirmed relation from two
    # already-retrieved endpoints.  The formal P1 path remains unchanged.
    relation_endpoint_supplement: bool = False

    @classmethod
    def from_toml(cls, path: Path | str) -> "HybridConfig":
        config_path = Path(path).resolve()
        try:
            raw_bytes = config_path.read_bytes()
            raw = tomllib.loads(raw_bytes.decode("utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise HybridConfigError(f"invalid Hybrid config {config_path}: {exc}") from exc
        if not isinstance(raw, dict):
            raise HybridConfigError("Hybrid config must be a TOML table")
        allowed = {
            "schema_version",
            "config_version",
            "enabled",
            "mode",
            "rrf_k",
            "fetch_k",
            "vector_search_k",
            "output_k",
            "channels",
            "guards",
            "protected_channels",
            "backend",
            "admission_mode",
            "evidence_hydration",
            "stage_timing",
            "location_entity_type_post_filter",
            "relation_endpoint_supplement",
        }
        unknown = sorted(set(raw) - allowed)
        if unknown:
            raise HybridConfigError(f"unknown Hybrid config key(s): {', '.join(unknown)}")
        schema_version = raw.get("schema_version")
        if schema_version not in {1, 2, 3}:
            raise HybridConfigError("Hybrid config schema_version must equal 1, 2 or 3")
        version = raw.get("config_version")
        if not isinstance(version, str) or not version.strip():
            raise HybridConfigError("Hybrid config config_version must be non-empty")
        enabled = raw.get("enabled", False)
        if type(enabled) is not bool:
            raise HybridConfigError("Hybrid config enabled must be boolean")
        mode = raw.get("mode", "rrf")
        if mode not in {"rrf", "weighted_rrf"}:
            raise HybridConfigError("Hybrid config mode must be rrf or weighted_rrf")

        def positive_int(name: str, default: int, *, exact: int | None = None) -> int:
            value = raw.get(name, default)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise HybridConfigError(f"Hybrid config {name} must be a positive integer")
            if exact is not None and value != exact:
                raise HybridConfigError(f"Hybrid config {name} must equal {exact}")
            return value

        rrf_k = positive_int("rrf_k", 20)
        fetch_k = positive_int("fetch_k", 20)
        vector_search_k = positive_int("vector_search_k", 200)
        output_k = positive_int("output_k", 20, exact=20)
        if fetch_k > 10000 or vector_search_k > 10000:
            raise HybridConfigError("Hybrid fetch limits must be at most 10000")

        channels = raw.get("channels", {})
        if not isinstance(channels, dict) or not channels:
            raise HybridConfigError("Hybrid channels must be a non-empty TOML table")
        weights: dict[str, float] = {}
        for name, value in channels.items():
            if name not in _ALLOWED_CHANNELS:
                raise HybridConfigError(f"unsupported Hybrid channel: {name}")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise HybridConfigError(f"Hybrid channel weight {name} must be numeric")
            if not math.isfinite(float(value)) or float(value) < 0:
                raise HybridConfigError(f"Hybrid channel weight {name} must be finite and non-negative")
            if float(value) == 0:
                continue
            weights[name] = float(value)
        if not {"bm25", "vector"} <= set(weights):
            raise HybridConfigError("Hybrid config must enable positive bm25 and vector weights")

        guards = raw.get("guards", {})
        if not isinstance(guards, dict):
            raise HybridConfigError("Hybrid guards must be a TOML table")
        unknown_guards = sorted(set(guards) - {"vector_intents", "skip_empty", "skip_ambiguous"})
        if unknown_guards:
            raise HybridConfigError(
                f"unknown Hybrid guard key(s): {', '.join(unknown_guards)}"
            )
        intents = guards.get("vector_intents", [
            "multi_keyword",
            "structured_filter",
            "acquisition",
            "theme",
            "location",
        ])
        if not isinstance(intents, list) or not intents or any(
            not isinstance(value, str) or not value.strip() for value in intents
        ):
            raise HybridConfigError("Hybrid guards.vector_intents must be non-empty strings")
        skip_empty = guards.get("skip_empty", True)
        skip_ambiguous = guards.get("skip_ambiguous", True)
        if type(skip_empty) is not bool or type(skip_ambiguous) is not bool:
            raise HybridConfigError("Hybrid empty/ambiguous guards must be boolean")
        protected_raw = raw.get("protected_channels", ["exact", "structured", "bm25"])
        if not isinstance(protected_raw, list) or not protected_raw:
            raise HybridConfigError("Hybrid protected_channels must be a non-empty array")
        protected = tuple(dict.fromkeys(str(value) for value in protected_raw))
        if any(value not in {"exact", "structured", "bm25"} for value in protected):
            raise HybridConfigError("Hybrid protected_channels may only contain P1 channels")
        backend = raw.get("backend", "legacy_rrf")
        if not isinstance(backend, str) or not backend.strip():
            raise HybridConfigError("Hybrid backend must be a non-empty string")
        admission_mode = raw.get(
            "admission_mode",
            "hard_anchor_competitive" if schema_version >= 3 else (
                "protected_incremental" if schema_version == 2 else "rrf"
            ),
        )
        if admission_mode not in {
            "rrf",
            "protected_incremental",
            "hard_anchor_competitive",
            "hard_anchor_rrf",
        }:
            raise HybridConfigError(
                "Hybrid admission_mode must be rrf, protected_incremental or hard_anchor_competitive"
            )
        evidence_hydration = raw.get("evidence_hydration", schema_version == 2)
        if type(evidence_hydration) is not bool:
            raise HybridConfigError("Hybrid evidence_hydration must be boolean")
        stage_timing = raw.get("stage_timing", False)
        if type(stage_timing) is not bool:
            raise HybridConfigError("Hybrid stage_timing must be boolean")
        location_entity_type_post_filter = raw.get(
            "location_entity_type_post_filter",
            False,
        )
        if type(location_entity_type_post_filter) is not bool:
            raise HybridConfigError(
                "Hybrid location_entity_type_post_filter must be boolean"
            )
        relation_endpoint_supplement = raw.get("relation_endpoint_supplement", False)
        if type(relation_endpoint_supplement) is not bool:
            raise HybridConfigError(
                "Hybrid relation_endpoint_supplement must be boolean"
            )
        return cls(
            schema_version=int(schema_version),
            config_version=version,
            enabled=enabled,
            mode=mode,
            rrf_k=rrf_k,
            fetch_k=fetch_k,
            vector_search_k=vector_search_k,
            output_k=output_k,
            channel_weights=tuple(sorted(weights.items())),
            vector_intents=tuple(dict.fromkeys(str(value) for value in intents)),
            skip_empty=skip_empty,
            skip_ambiguous=skip_ambiguous,
            path=config_path,
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
            protected_channels=protected,
            backend=backend,
            admission_mode=admission_mode,
            evidence_hydration=evidence_hydration,
            stage_timing=stage_timing,
            location_entity_type_post_filter=location_entity_type_post_filter,
            relation_endpoint_supplement=relation_endpoint_supplement,
        )

    @property
    def channels(self) -> tuple[str, ...]:
        return tuple(sorted((name for name, value in self.channel_weights if value > 0), key=lambda item: _CHANNEL_ORDER[item]))

    def weight(self, channel: str) -> float:
        return dict(self.channel_weights).get(channel, 0.0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "config_version": self.config_version,
            "enabled": self.enabled,
            "mode": self.mode,
            "rrf_k": self.rrf_k,
            "fetch_k": self.fetch_k,
            "vector_search_k": self.vector_search_k,
            "output_k": self.output_k,
            "channel_weights": dict(self.channel_weights),
            "vector_intents": list(self.vector_intents),
            "skip_empty": self.skip_empty,
            "skip_ambiguous": self.skip_ambiguous,
            "path": str(self.path),
            "sha256": self.sha256,
            "protected_channels": list(self.protected_channels),
            "backend": self.backend,
            "admission_mode": self.admission_mode,
            "evidence_hydration": self.evidence_hydration,
            "stage_timing": self.stage_timing,
            "location_entity_type_post_filter": self.location_entity_type_post_filter,
            "relation_endpoint_supplement": self.relation_endpoint_supplement,
        }


@dataclass(frozen=True, slots=True)
class HybridFusionResult:
    """Stable result shape shared by enabled and disabled Hybrid paths."""

    candidates: tuple[FusedCandidate, ...]
    weak_candidates: tuple[FusedCandidate, ...]
    build_id: str | None
    query: str | None
    query_terms: tuple[str, ...]
    enabled: bool
    mode: HybridMode | Literal[
        "p1_fallback",
        "protected_incremental",
        "hard_anchor_competitive",
        "hard_anchor_rrf",
    ]
    rrf_k: int | None
    fetch_k: int | None
    channel_counts: Mapping[str, int] = field(default_factory=dict)

    @property
    def all_candidates(self) -> tuple[FusedCandidate, ...]:
        return self.candidates + self.weak_candidates

    @property
    def total(self) -> int:
        return len(self.candidates)

    @property
    def total_weak(self) -> int:
        return len(self.weak_candidates)

    def grouped(self, *, include_weak: bool = False) -> dict[str, tuple[FusedCandidate, ...]]:
        grouped: dict[str, list[FusedCandidate]] = defaultdict(list)
        values = self.all_candidates if include_weak else self.candidates
        for candidate in values:
            grouped[candidate.entity_type].append(candidate)
        return {key: tuple(grouped[key]) for key in sorted(grouped)}

    def as_dict(self) -> dict[str, Any]:
        return {
            "build_id": self.build_id,
            "query": self.query,
            "query_terms": list(self.query_terms),
            "enabled": self.enabled,
            "mode": self.mode,
            "rrf_k": self.rrf_k,
            "fetch_k": self.fetch_k,
            "channel_counts": dict(self.channel_counts),
            "candidates": [
                {
                    "entity_id": candidate.entity_id,
                    "score": candidate.score,
                    "channels": list(candidate.channels),
                    "channel_ranks": candidate.diagnostics.get("channel_ranks", {}),
                }
                for candidate in self.candidates
            ],
            "weak_entity_ids": [candidate.entity_id for candidate in self.weak_candidates],
        }


def _normalise(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(str(value) for value in values if str(value)))


def _channel_name(value: str | Channel) -> str:
    name = str(value)
    if name not in _ALLOWED_CHANNELS:
        raise ValueError(f"unsupported Hybrid channel: {name}")
    return name


def _flatten_channel_results(
    channel_results: Mapping[str | Channel, Iterable[Candidate]],
) -> dict[str, tuple[Candidate, ...]]:
    flattened: dict[str, tuple[Candidate, ...]] = {}
    for raw_channel in sorted(channel_results, key=str):
        channel = _channel_name(raw_channel)
        if channel in flattened:
            raise ValueError(f"duplicate Hybrid channel: {channel}")
        values = tuple(channel_results[raw_channel])
        if any(not isinstance(candidate, Candidate) for candidate in values):
            raise TypeError("Hybrid channel results must contain Candidate values")
        for candidate in values:
            if candidate.channel != channel:
                raise ValueError(
                    f"candidate channel {candidate.channel} does not match mapping key {channel}"
                )
        flattened[channel] = values
    return flattened


def _ranked_unique(values: Sequence[Candidate], *, fetch_k: int) -> tuple[tuple[int, Candidate], ...]:
    if fetch_k < 1:
        raise ValueError("Hybrid fetch_k must be positive")
    seen: set[str] = set()
    ranked: list[tuple[int, Candidate]] = []
    for rank, candidate in enumerate(values[:fetch_k], 1):
        if candidate.entity_id in seen:
            continue
        seen.add(candidate.entity_id)
        ranked.append((rank, candidate))
    return tuple(ranked)


def _channel_fetch_k(config: HybridConfig, channel: str) -> int:
    """Return the candidate budget for one Hybrid channel.

    ``fetch_k`` is the lexical/structured RRF budget.  The semantic channel
    has an explicitly separate ``vector_search_k`` budget; truncating it to
    ``fetch_k`` would make a valid vector Top200 hit invisible before RRF or
    P2.5 post-filter/admission can inspect it.
    """

    return config.vector_search_k if channel == "vector" else config.fetch_k


def _best_diagnostic_value(candidates: Sequence[Candidate], key: str) -> Any:
    for candidate in candidates:
        if key in candidate.diagnostics:
            return candidate.diagnostics[key]
    return None


def _term_coverage(candidates: Sequence[Candidate], query_terms: Sequence[str]) -> float:
    normalized_terms = {_normalise(value) for value in query_terms if _normalise(value)}
    if not normalized_terms:
        return 0.0
    matched: set[str] = set()
    for candidate in candidates:
        values = candidate.diagnostics.get(
            "surface_matched_terms",
            candidate.diagnostics.get("matched_terms", ()),
        )
        if isinstance(values, str):
            values = (values,)
        if isinstance(values, Iterable):
            matched.update(_normalise(value) for value in values)
    return len(matched & normalized_terms) / len(normalized_terms)


def _make_hybrid_candidate(
    entity_id: str,
    entries: Sequence[tuple[str, int, Candidate]],
    *,
    score: float,
    query: str | None,
    query_terms: Sequence[str],
    relationship_enabled: bool,
    config: HybridConfig,
) -> FusedCandidate:
    candidates = tuple(entry[2] for entry in entries)
    channels = tuple(sorted({entry[0] for entry in entries}, key=lambda item: _CHANNEL_ORDER[item]))
    matched_fields = tuple(sorted({field for candidate in candidates for field in candidate.matched_fields}))
    evidence_ids = _unique(
        evidence
        for candidate in candidates
        for evidence in candidate.evidence_ids
    )
    reasons = _unique(
        reason
        for candidate in candidates
        for reason in candidate.reasons
    )
    ranks = {channel: rank for channel, rank, _ in entries}
    contributions = {
        channel: config.weight(channel) / (config.rrf_k + rank)
        for channel, rank, _ in entries
    }
    layers = [relation_layer(candidate, relationship_enabled=relationship_enabled) for candidate in candidates]
    if "direct" in layers:
        layer = "direct"
    elif "cooccurrence" in layers:
        layer = "cooccurrence"
    elif "weak" in layers:
        layer = "weak"
    else:
        layer = "none"
    exact_match = any(
        candidate.channel == "exact"
        and candidate.diagnostics.get("hit_channel") != "fuzzy"
        for candidate in candidates
    )
    term_coverage = _term_coverage(candidates, query_terms)
    entity_type = _best_diagnostic_value(candidates, "entity_type") or "unknown"
    channel_diagnostics: dict[str, Any] = {}
    channel_scores: dict[str, float] = {}
    for channel, _, candidate in entries:
        channel_diagnostics.setdefault(channel, []).append(dict(candidate.diagnostics))
        channel_scores[channel] = max(channel_scores.get(channel, float("-inf")), candidate.raw_score)
    diagnostics: dict[str, Any] = {
        "entity_type": str(entity_type),
        "channel_diagnostics": channel_diagnostics,
        "channel_scores": channel_scores,
        "channel_ranks": ranks,
        "channel_contributions": contributions,
        "hybrid_score": score,
        "rrf_score": score,
        "hybrid_mode": config.mode,
        "hybrid_config_version": config.config_version,
        "hybrid_config_sha256": config.sha256,
        "matched_terms": tuple(sorted({
            _normalise(value)
            for candidate in candidates
            for value in (candidate.diagnostics.get("matched_terms") or ())
            if _normalise(value)
        })),
        "surface_matched_terms": tuple(sorted({
            _normalise(value)
            for candidate in candidates
            for value in (
                candidate.diagnostics.get("surface_matched_terms")
                or candidate.diagnostics.get("matched_terms")
                or ()
            )
            if _normalise(value)
        })),
        "term_coverage": term_coverage,
        "relation_layer": layer,
        "evidence_count": len(evidence_ids),
    }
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
        value = _best_diagnostic_value(candidates, metadata_key)
        if value is not None:
            diagnostics[metadata_key] = value
    features = CandidateFeatures(
        exact_match=exact_match,
        all_terms=any(
            bool(candidate.diagnostics.get("all_terms"))
            or "all_terms" in candidate.matched_fields
            or bool(candidate.diagnostics.get("surface_all_terms"))
            for candidate in candidates
        ),
        term_coverage=term_coverage,
        relation_layer=layer,  # type: ignore[arg-type]
        channel_priority=0,
        channel_diversity=len(channels),
        evidence_count=len(evidence_ids),
        normalized_score=score,
        matched_terms=tuple(diagnostics["matched_terms"]),
        name_match_priority=max(
            (candidate_name_match_priority(candidate) for candidate in candidates),
            default=0,
        ),
    )
    return FusedCandidate(
        entity_id=entity_id,
        build_id=candidates[0].build_id,
        score=score,
        channels=channels,
        matched_fields=matched_fields,
        evidence_ids=evidence_ids,
        reasons=reasons,
        diagnostics=diagnostics,
        features=features,
    )


def _hybrid_sort_key(candidate: FusedCandidate) -> tuple[Any, ...]:
    features = candidate.features
    # Exact identity is a hard guard.  Every other eligible candidate is
    # ordered by the rank-fusion score, then by stable ID.
    return (
        -int(features.exact_match),
        -int(features.direct_relation),
        -int(features.cooccurrence_relation),
        -float(candidate.score),
        candidate.entity_id,
    )


def fuse_ranked_candidates(
    channel_results: Mapping[str | Channel, Iterable[Candidate]],
    *,
    config: HybridConfig,
    query: str | None = None,
    query_terms: Sequence[str] = (),
    relationship_enabled: bool = False,
    build_id: str | None = None,
) -> HybridFusionResult:
    """Fuse ranked channel candidates using deterministic (weighted) RRF."""

    if config.mode not in {"rrf", "weighted_rrf"}:
        raise ValueError(f"unsupported Hybrid mode: {config.mode}")
    channels = _flatten_channel_results(channel_results)
    selected = {
        channel: values
        for channel, values in channels.items()
        if channel in config.channels
    }
    builds = {candidate.build_id for values in selected.values() for candidate in values}
    if build_id is not None and builds and builds != {build_id}:
        raise ValueError("Hybrid candidate build IDs do not match requested build")
    if len(builds) > 1:
        raise ValueError("cannot Hybrid-fuse candidates from different builds")
    selected_build = build_id or (next(iter(builds)) if builds else None)
    aggregate: dict[str, list[tuple[str, int, Candidate]]] = defaultdict(list)
    scores: dict[str, float] = defaultdict(float)
    counts: dict[str, int] = {}
    for channel in sorted(selected, key=lambda item: _CHANNEL_ORDER[item]):
        ranked = _ranked_unique(
            selected[channel],
            fetch_k=_channel_fetch_k(config, channel),
        )
        counts[channel] = len(ranked)
        weight = config.weight(channel)
        for rank, candidate in ranked:
            aggregate[candidate.entity_id].append((channel, rank, candidate))
            scores[candidate.entity_id] += weight / (config.rrf_k + rank)
    fused = [
        _make_hybrid_candidate(
            entity_id,
            tuple(entries),
            score=scores[entity_id],
            query=query,
            query_terms=query_terms,
            relationship_enabled=relationship_enabled,
            config=config,
        )
        for entity_id, entries in aggregate.items()
    ]
    fused.sort(key=_hybrid_sort_key)
    main = tuple(candidate for candidate in fused if not candidate.features.weak_relation)
    weak = tuple(candidate for candidate in fused if candidate.features.weak_relation)
    return HybridFusionResult(
        candidates=main[: config.output_k],
        weak_candidates=weak[: config.output_k],
        build_id=selected_build,
        query=query,
        query_terms=_unique(_normalise(value) for value in query_terms),
        enabled=True,
        mode=config.mode,
        rrf_k=config.rrf_k,
        fetch_k=config.fetch_k,
        channel_counts=counts,
    )


def _merge_vector_diagnostics(
    candidate: FusedCandidate,
    vector_candidate: Candidate,
    *,
    rank: int,
) -> FusedCandidate:
    """Attach vector provenance without changing the protected P1 score/order."""

    channels = tuple(dict.fromkeys((*candidate.channels, "vector")))
    evidence_ids = _unique((*candidate.evidence_ids, *vector_candidate.evidence_ids))
    diagnostics = dict(candidate.diagnostics)
    diagnostics.update(
        {
            "vector_admitted": True,
            "vector_rank": rank,
            "vector_score": float(vector_candidate.raw_score),
            "vector_diagnostics": dict(vector_candidate.diagnostics),
        }
    )
    channel_diagnostics = dict(diagnostics.get("channel_diagnostics") or {})
    channel_diagnostics["vector"] = dict(vector_candidate.diagnostics)
    diagnostics["channel_diagnostics"] = channel_diagnostics
    features = replace(candidate.features, channel_diversity=len(channels))
    return replace(
        candidate,
        channels=channels,
        evidence_ids=evidence_ids,
        diagnostics=diagnostics,
        features=features,
    )


def fuse_protected_candidates(
    channel_results: Mapping[str | Channel, Iterable[Candidate]],
    *,
    config: HybridConfig,
    query: str | None = None,
    query_terms: Sequence[str] = (),
    relationship_enabled: bool = False,
    build_id: str | None = None,
) -> HybridFusionResult:
    """Admit semantic candidates incrementally behind the complete P1 result.

    Exact, structured and BM25 are fused by the published P1 sorter first.  A
    vector hit can enrich an existing entity, but it cannot change that
    entity's protected score or overtake a P1 entity.  A vector-only entity is
    appended in deterministic vector-rank order and remains subject to the
    evidence hydrator in the application layer.
    """

    channels = _flatten_channel_results(channel_results)
    selected_builds = {
        candidate.build_id
        for values in channels.values()
        for candidate in values
    }
    if build_id is not None and selected_builds and selected_builds != {build_id}:
        raise ValueError("Hybrid candidate build IDs do not match requested build")
    if len(selected_builds) > 1:
        raise ValueError("cannot Hybrid-fuse candidates from different builds")
    selected_build = build_id or (next(iter(selected_builds)) if selected_builds else None)

    protected = {
        channel: values
        for channel, values in channels.items()
        if channel in config.protected_channels
    }
    p1 = fuse_candidates(
        protected,
        query=query,
        query_terms=query_terms,
        relationship_enabled=relationship_enabled,
        build_id=selected_build,
    )
    vector_values = channels.get("vector", ())
    ranked_vector = _ranked_unique(
        vector_values,
        fetch_k=_channel_fetch_k(config, "vector"),
    )
    vector_by_entity = {
        candidate.entity_id: (rank, candidate)
        for rank, candidate in ranked_vector
    }
    p1_ids = {candidate.entity_id for candidate in p1.all_candidates}
    admitted_p1 = tuple(
        _merge_vector_diagnostics(candidate, vector_by_entity[candidate.entity_id][1], rank=vector_by_entity[candidate.entity_id][0])
        if candidate.entity_id in vector_by_entity
        else candidate
        for candidate in p1.candidates
    )
    admitted_weak = tuple(
        _merge_vector_diagnostics(candidate, vector_by_entity[candidate.entity_id][1], rank=vector_by_entity[candidate.entity_id][0])
        if candidate.entity_id in vector_by_entity
        else candidate
        for candidate in p1.weak_candidates
    )
    incremental: list[FusedCandidate] = []
    for rank, candidate in ranked_vector:
        if candidate.entity_id in p1_ids:
            continue
        score = config.weight("vector") / (config.rrf_k + rank)
        incremental.append(
            _make_hybrid_candidate(
                candidate.entity_id,
                (("vector", rank, candidate),),
                score=score,
                query=query,
                query_terms=query_terms,
                relationship_enabled=relationship_enabled,
                config=config,
            )
        )
    incremental.sort(key=_hybrid_sort_key)
    counts = {
        channel: len(values)
        for channel, values in channels.items()
        if channel in {*config.protected_channels, "vector"}
    }
    # The P1 result occupies the first output slots.  Vector-only entities may
    # fill holes, but must never extend the response past output_k or reorder a
    # reliable P1 result.  The previous implementation appended output_k
    # semantic entities after the complete P1 list, which made the supposedly
    # protected mode return more than the contractually allowed Top20.
    protected_main = admitted_p1[: config.output_k]
    remaining_slots = max(0, config.output_k - len(protected_main))
    return HybridFusionResult(
        candidates=protected_main + tuple(incremental[:remaining_slots]),
        weak_candidates=admitted_weak,
        build_id=selected_build,
        query=query,
        query_terms=_unique(_normalise(value) for value in query_terms),
        enabled=True,
        mode="protected_incremental",
        rrf_k=config.rrf_k,
        fetch_k=config.fetch_k,
        channel_counts=counts,
    )


def candidate_admission_class(
    candidate: Candidate,
    *,
    relationship_enabled: bool = False,
) -> Literal["hard_anchor", "competitive", "weak"]:
    """Classify one raw candidate for the P2.2 admission protocol.

    The classification is intentionally conservative.  A channel name alone
    never makes a structured row hard unless the producer recorded an
    explicit filter/anchor or a confirmed relationship.  BM25 and Vector are
    always competitive, even when their raw score is unusually large.
    """

    explicit = str(candidate.diagnostics.get("admission_class") or "").casefold()
    if explicit in {"hard", "hard_anchor", "anchor"}:
        return "hard_anchor"
    if explicit in {"weak", "weak_relation"}:
        return "weak"
    if explicit in {"competitive", "rrf"}:
        return "competitive"
    if bool(candidate.diagnostics.get("weak", False)) or bool(
        candidate.diagnostics.get("weak_relation", False)
    ):
        return "weak"
    layer = relation_layer(candidate, relationship_enabled=relationship_enabled)
    if layer == "direct":
        return "hard_anchor"
    if layer == "weak":
        return "weak"
    if candidate.channel == "exact":
        return "hard_anchor"
    if candidate.channel == "structured" and (
        bool(candidate.diagnostics.get("explicit_structured"))
        or bool(candidate.diagnostics.get("explicit_filter"))
        or bool(candidate.diagnostics.get("structured_anchor"))
        or bool(candidate.diagnostics.get("confirmed_relation"))
    ):
        return "hard_anchor"
    return "competitive"


def _mark_admission(
    candidate: FusedCandidate,
    admission_class: Literal["hard_anchor", "competitive", "weak"],
    entries: Sequence[tuple[str, int, Candidate]],
) -> FusedCandidate:
    diagnostics = dict(candidate.diagnostics)
    diagnostics["admission_class"] = admission_class
    reasons = tuple(
        dict.fromkeys(
            str(value)
            for _, _, raw in entries
            for value in (
                raw.diagnostics.get("admission_reason"),
                raw.diagnostics.get("hard_anchor_reason"),
            )
            if value
        )
    )
    if reasons:
        diagnostics["admission_reasons"] = reasons
    return replace(candidate, diagnostics=diagnostics)


def _location_semantic_guard(
    hard: Sequence[FusedCandidate],
    competitive: Sequence[FusedCandidate],
    ranked_by_channel: Mapping[str, Sequence[tuple[int, Candidate]]],
    *,
    config: HybridConfig,
) -> tuple[FusedCandidate, ...]:
    """Keep post-filtered location semantics from losing the last slot.

    A location query can have twenty lexical candidates with slightly larger
    RRF contributions even though a valid location is present in the semantic
    Top200.  The post-filtered semantic Top ``fetch_k`` is therefore a bounded
    coverage guard: it may replace only the tail of the *competitive* pool.
    Hard P1 anchors are never eligible for replacement, and the result remains
    capped at ``output_k``.
    """

    hard_main = tuple(hard[: config.output_k])
    slots = max(0, config.output_k - len(hard_main))
    selected = list(competitive[:slots])
    if (
        not config.location_entity_type_post_filter
        or slots == 0
        or not selected
    ):
        return hard_main + tuple(selected)

    vector_guard: list[str] = []
    for rank, candidate in ranked_by_channel.get("vector", ()):
        if rank > config.fetch_k:
            break
        if candidate.diagnostics.get("vector_entity_type_filter") == "post_filter":
            vector_guard.append(candidate.entity_id)
    if not vector_guard:
        return hard_main + tuple(selected)

    competitive_by_id = {candidate.entity_id: candidate for candidate in competitive}
    guard_ids = set(vector_guard)
    selected_ids = {candidate.entity_id for candidate in selected}
    replacement_indexes = [
        index
        for index, candidate in enumerate(selected)
        if candidate.entity_id not in guard_ids
    ]
    for entity_id in vector_guard:
        candidate = competitive_by_id.get(entity_id)
        if candidate is None or entity_id in selected_ids or not replacement_indexes:
            continue
        index = replacement_indexes.pop()
        diagnostics = dict(candidate.diagnostics)
        diagnostics["location_semantic_guard"] = True
        selected[index] = replace(candidate, diagnostics=diagnostics)
        selected_ids.add(entity_id)
    return hard_main + tuple(selected)


def fuse_hard_anchor_candidates(
    channel_results: Mapping[str | Channel, Iterable[Candidate]],
    *,
    config: HybridConfig,
    query: str | None = None,
    query_terms: Sequence[str] = (),
    relationship_enabled: bool = False,
    build_id: str | None = None,
) -> HybridFusionResult:
    """Fuse P2.2 hard anchors and the remaining competitive pool.

    Hard anchors are sorted by the existing P1 deterministic sorter using only
    hard evidence.  For entities already protected by an anchor, BM25/Vector
    provenance is merged without changing that protected score.  Entities
    without a hard anchor compete with weighted/unweighted RRF and can fill
    the remaining output slots.  This is the key distinction from P2.1's
    ``protected_incremental`` mode.
    """

    channels = _flatten_channel_results(channel_results)
    builds = {
        candidate.build_id
        for values in channels.values()
        for candidate in values
    }
    if build_id is not None and builds and builds != {build_id}:
        raise ValueError("Hybrid candidate build IDs do not match requested build")
    if len(builds) > 1:
        raise ValueError("cannot Hybrid-fuse candidates from different builds")
    selected_build = build_id or (next(iter(builds)) if builds else None)

    ranked_by_channel = {
        channel: _ranked_unique(
            values,
            fetch_k=_channel_fetch_k(config, channel),
        )
        for channel, values in channels.items()
    }
    counts = {channel: len(values) for channel, values in ranked_by_channel.items()}
    by_entity: dict[str, list[tuple[str, int, Candidate]]] = defaultdict(list)
    classes: dict[tuple[str, int, str], str] = {}
    for channel in sorted(ranked_by_channel, key=lambda item: _CHANNEL_ORDER[item]):
        for rank, candidate in ranked_by_channel[channel]:
            admission = candidate_admission_class(
                candidate,
                relationship_enabled=relationship_enabled,
            )
            classes[(candidate.entity_id, rank, channel)] = admission
            by_entity[candidate.entity_id].append((channel, rank, candidate))

    hard_ids = {
        entity_id
        for entity_id, entries in by_entity.items()
        if any(
            classes[(entity_id, rank, channel)] == "hard_anchor"
            for channel, rank, _ in entries
        )
    }
    hard_raw: dict[str, list[Candidate]] = defaultdict(list)
    for entity_id in sorted(hard_ids):
        for channel, rank, candidate in by_entity[entity_id]:
            if classes[(entity_id, rank, channel)] == "hard_anchor":
                hard_raw[channel].append(candidate)
    hard_result = fuse_candidates(
        hard_raw,
        query=query,
        query_terms=query_terms,
        relationship_enabled=relationship_enabled,
        build_id=selected_build,
    )
    hard: list[FusedCandidate] = []
    for base in hard_result.candidates:
        entries = tuple(
            entry
            for entry in by_entity[base.entity_id]
            if classes[(base.entity_id, entry[1], entry[0])] != "weak"
        )
        merged = _make_hybrid_candidate(
            base.entity_id,
            entries,
            score=base.score,
            query=query,
            query_terms=query_terms,
            relationship_enabled=relationship_enabled,
            config=config,
        )
        hard.append(_mark_admission(merged, "hard_anchor", entries))

    competitive: list[FusedCandidate] = []
    weak: list[FusedCandidate] = []
    for entity_id, entries in sorted(by_entity.items()):
        if entity_id in hard_ids:
            continue
        competitive_entries = tuple(
            entry
            for entry in entries
            if classes[(entity_id, entry[1], entry[0])] == "competitive"
            and entry[0] in config.channels
        )
        weak_entries = tuple(
            entry
            for entry in entries
            if classes[(entity_id, entry[1], entry[0])] == "weak"
        )
        if competitive_entries:
            score = sum(
                config.weight(channel) / (config.rrf_k + rank)
                for channel, rank, _ in competitive_entries
            )
            value = _make_hybrid_candidate(
                entity_id,
                competitive_entries,
                score=score,
                query=query,
                query_terms=query_terms,
                relationship_enabled=relationship_enabled,
                config=config,
            )
            competitive.append(_mark_admission(value, "competitive", competitive_entries))
        elif weak_entries:
            score = sum(
                config.weight(channel) / (config.rrf_k + rank)
                for channel, rank, _ in weak_entries
            )
            value = _make_hybrid_candidate(
                entity_id,
                weak_entries,
                score=score,
                query=query,
                query_terms=query_terms,
                relationship_enabled=relationship_enabled,
                config=config,
            )
            weak.append(_mark_admission(value, "weak", weak_entries))

    competitive.sort(key=_hybrid_sort_key)
    weak.sort(key=_hybrid_sort_key)
    main = _location_semantic_guard(
        hard,
        competitive,
        ranked_by_channel,
        config=config,
    )
    return HybridFusionResult(
        candidates=main,
        weak_candidates=tuple(weak[: config.output_k]),
        build_id=selected_build,
        query=query,
        query_terms=_unique(_normalise(value) for value in query_terms),
        enabled=True,
        mode=(
            "hard_anchor_rrf"
            if config.admission_mode == "hard_anchor_rrf"
            else "hard_anchor_competitive"
        ),
        rrf_k=config.rrf_k,
        fetch_k=config.fetch_k,
        channel_counts=counts,
    )


class HybridEngine:
    """One interface for enabled Hybrid and exact P1 fallback behavior."""

    def __init__(self, config: HybridConfig, *, enabled: bool | None = None) -> None:
        self.config = config
        self.enabled = config.enabled if enabled is None else bool(enabled)

    def fuse(
        self,
        channel_results: Mapping[str | Channel, Iterable[Candidate]],
        *,
        query: str | None = None,
        query_terms: Sequence[str] = (),
        relationship_enabled: bool = False,
        build_id: str | None = None,
        vector_allowed: bool = True,
    ) -> HybridFusionResult:
        """Fuse or fall back without changing the caller's channel contract."""

        if not self.enabled or not vector_allowed:
            raw = {
                str(channel): tuple(values)
                for channel, values in channel_results.items()
                if str(channel) != "vector"
            }
            fallback: FusionResult = fuse_candidates(
                raw,
                query=query,
                query_terms=query_terms,
                relationship_enabled=relationship_enabled,
                build_id=build_id,
            )
            return HybridFusionResult(
                candidates=fallback.candidates,
                weak_candidates=fallback.weak_candidates,
                build_id=fallback.build_id,
                query=fallback.query,
                query_terms=fallback.query_terms,
                enabled=False,
                mode="p1_fallback",
                rrf_k=None,
                fetch_k=None,
                channel_counts={
                    str(channel): len(tuple(values))
                    for channel, values in raw.items()
                },
            )
        if self.config.admission_mode == "protected_incremental":
            return fuse_protected_candidates(
                channel_results,
                config=self.config,
                query=query,
                query_terms=query_terms,
                relationship_enabled=relationship_enabled,
                build_id=build_id,
            )
        if self.config.admission_mode in {"hard_anchor_competitive", "hard_anchor_rrf"}:
            return fuse_hard_anchor_candidates(
                channel_results,
                config=self.config,
                query=query,
                query_terms=query_terms,
                relationship_enabled=relationship_enabled,
                build_id=build_id,
            )
        return fuse_ranked_candidates(
            channel_results,
            config=self.config,
            query=query,
            query_terms=query_terms,
            relationship_enabled=relationship_enabled,
            build_id=build_id,
        )


def vector_route_allowed(plan: Any, config: HybridConfig) -> bool:
    """Apply the registered semantic route guards before vector fusion."""

    if plan is None:
        return True
    if config.skip_empty and bool(getattr(plan, "is_empty", False)):
        return False
    if config.skip_ambiguous and bool(getattr(plan, "is_ambiguous", False)):
        return False
    # Explicit PvP requests have a dedicated structured path.  A semantic
    # candidate cannot prove the requested numeric context, so keep Vector
    # out of that route even when the intent itself is registered.
    if str(getattr(plan, "stat_context", "any")) == "pvp":
        return False
    intent = getattr(getattr(plan, "intent", None), "value", getattr(plan, "intent", None))
    return str(intent) in set(config.vector_intents)


__all__ = [
    "HybridConfig",
    "HybridConfigError",
    "HybridEngine",
    "HybridFusionResult",
    "HybridMode",
    "HybridAdmissionMode",
    "candidate_admission_class",
    "fuse_hard_anchor_candidates",
    "fuse_protected_candidates",
    "fuse_ranked_candidates",
    "vector_route_allowed",
]

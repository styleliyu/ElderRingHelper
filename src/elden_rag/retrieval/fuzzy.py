"""Bounded typo-tolerant lookup over immutable entity names and aliases."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Any
import tomllib
import unicodedata

from elden_rag.retrieval.base import SearchRequest, content_scope_allows
from elden_rag.storage.repository import ReadOnlyRepository


class FuzzyConfigError(ValueError):
    """Raised when typo-tolerant retrieval is configured unsafely."""


@dataclass(frozen=True, slots=True)
class FuzzySearchConfig:
    schema_version: int
    config_version: str
    enabled: bool
    min_query_length: int
    short_query_length: int
    max_edit_distance: int
    min_similarity: float
    max_candidates: int
    max_results: int
    max_delete_variants: int
    max_bucket_size: int
    path: Path
    sha256: str

    @classmethod
    def from_toml(cls, path: Path | str) -> "FuzzySearchConfig":
        config_path = Path(path).resolve()
        try:
            raw_bytes = config_path.read_bytes()
            raw = tomllib.loads(raw_bytes.decode("utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise FuzzyConfigError(f"invalid fuzzy config {config_path}: {exc}") from exc
        if raw.get("schema_version") != 1:
            raise FuzzyConfigError("fuzzy config schema_version must equal 1")
        version = raw.get("config_version")
        if not isinstance(version, str) or not version:
            raise FuzzyConfigError("fuzzy config config_version must be non-empty")
        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            raise FuzzyConfigError("fuzzy config enabled must be boolean")
        limits = raw.get("limits")
        if not isinstance(limits, dict):
            raise FuzzyConfigError("fuzzy config limits must be a TOML table")

        def integer(name: str, minimum: int, maximum: int) -> int:
            value = limits.get(name)
            if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
                raise FuzzyConfigError(f"fuzzy limits.{name} must be {minimum}..{maximum}")
            return value

        min_query_length = integer("min_query_length", 2, 16)
        short_query_length = integer("short_query_length", min_query_length, 32)
        max_edit_distance = integer("max_edit_distance", 1, 2)
        max_candidates = integer("max_candidates", 1, 10000)
        max_results = integer("max_results", 1, 1000)
        max_delete_variants = integer("max_delete_variants", 1, 10000)
        max_bucket_size = integer("max_bucket_size", 1, 10000)
        min_similarity = limits.get("min_similarity")
        if (
            isinstance(min_similarity, bool)
            or not isinstance(min_similarity, (int, float))
            or not 0.5 <= float(min_similarity) <= 1.0
        ):
            raise FuzzyConfigError("fuzzy limits.min_similarity must be 0.5..1.0")
        return cls(
            schema_version=1,
            config_version=version,
            enabled=enabled,
            min_query_length=min_query_length,
            short_query_length=short_query_length,
            max_edit_distance=max_edit_distance,
            min_similarity=float(min_similarity),
            max_candidates=max_candidates,
            max_results=max_results,
            max_delete_variants=max_delete_variants,
            max_bucket_size=max_bucket_size,
            path=config_path,
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
        )


def normalize_fuzzy_text(value: str) -> str:
    """Fold spelling while discarding separators, never semantic content."""

    folded = unicodedata.normalize("NFKC", value).casefold()
    return "".join(char for char in folded if unicodedata.category(char)[0] in {"L", "N", "S"})


def bounded_damerau_levenshtein(left: str, right: str, limit: int) -> int | None:
    """Return optimal-string-alignment distance, stopping beyond ``limit``."""

    if left == right:
        return 0
    if abs(len(left) - len(right)) > limit:
        return None
    if len(left) > len(right):
        left, right = right, left
    previous_previous: list[int] | None = None
    previous = list(range(len(right) + 1))
    for left_index, left_char in enumerate(left, start=1):
        current = [left_index]
        row_minimum = left_index
        for right_index, right_char in enumerate(right, start=1):
            cost = 0 if left_char == right_char else 1
            value = min(
                current[right_index - 1] + 1,
                previous[right_index] + 1,
                previous[right_index - 1] + cost,
            )
            if (
                previous_previous is not None
                and left_index > 1
                and right_index > 1
                and left_char == right[right_index - 2]
                and left[left_index - 2] == right_char
            ):
                value = min(value, previous_previous[right_index - 2] + 1)
            current.append(value)
            row_minimum = min(row_minimum, value)
        if row_minimum > limit:
            return None
        previous_previous, previous = previous, current
    distance = previous[-1]
    return distance if distance <= limit else None


def _delete_signatures(value: str, distance: int, *, limit: int) -> tuple[str, ...]:
    signatures = {value}
    frontier = {value}
    for _ in range(distance):
        next_frontier: set[str] = set()
        for item in sorted(frontier):
            next_frontier.update(item[:index] + item[index + 1 :] for index in range(len(item)))
            if len(signatures) + len(next_frontier) >= limit:
                break
        additions = set(sorted(next_frontier - signatures)[: max(0, limit - len(signatures))])
        signatures.update(additions)
        frontier = additions
        if not frontier or len(signatures) >= limit:
            break
    return tuple(sorted(signatures, key=lambda item: (-len(item), item)))


class FuzzyAliasIndex:
    """A SymSpell-style deletion index with hard candidate and bucket bounds."""

    def __init__(self, repository: ReadOnlyRepository, config: FuzzySearchConfig) -> None:
        self.repository = repository
        self.config = config
        self.records: tuple[dict[str, Any], ...] = ()
        self.deletions: dict[str, tuple[int, ...]] = {}
        self.last_diagnostics: dict[str, Any] = {
            "candidate_count": 0,
            "candidate_truncated": False,
            "result_count": 0,
        }
        if not config.enabled:
            return
        records: list[dict[str, Any]] = []
        buckets: dict[str, list[int]] = defaultdict(list)
        bucket_counts: dict[tuple[str, str], int] = defaultdict(int)
        for source in repository.iter_alias_records():
            normalized = normalize_fuzzy_text(str(source.get("alias") or ""))
            if len(normalized) < config.min_query_length:
                continue
            record = {**source, "fuzzy_normalized_alias": normalized}
            record_index = len(records)
            records.append(record)
            for signature in _delete_signatures(
                normalized,
                config.max_edit_distance,
                limit=config.max_delete_variants,
            ):
                bucket = buckets[signature]
                partition = (signature, str(source.get("entity_id") or ""))
                if bucket_counts[partition] < config.max_bucket_size:
                    bucket.append(record_index)
                    bucket_counts[partition] += 1
        self.records = tuple(records)
        self.deletions = {key: tuple(value) for key, value in buckets.items()}

    def find(self, request: SearchRequest) -> tuple[dict[str, Any], ...]:
        query = normalize_fuzzy_text(request.normalized_query)
        if not self.config.enabled or len(query) < self.config.min_query_length:
            self.last_diagnostics = {
                "candidate_count": 0,
                "candidate_truncated": False,
                "result_count": 0,
            }
            return ()
        edit_limit = 1 if len(query) <= self.config.short_query_length else self.config.max_edit_distance
        record_indexes: list[int] = []
        seen_indexes: set[int] = set()
        truncated = False
        signatures = _delete_signatures(
            query,
            edit_limit,
            limit=self.config.max_delete_variants,
        )
        for signature in signatures:
            bucket_count = 0
            for record_index in self.deletions.get(signature, ()):
                record = self.records[record_index]
                if request.allowed_entity_ids is not None and record.get("entity_id") not in request.allowed_entity_ids:
                    continue
                if request.entity_types and record.get("entity_type") not in request.entity_types:
                    continue
                if not content_scope_allows(record.get("is_dlc"), request.content_scope):
                    continue
                if bucket_count >= self.config.max_bucket_size:
                    break
                bucket_count += 1
                if record_index in seen_indexes:
                    continue
                if len(record_indexes) >= self.config.max_candidates:
                    truncated = True
                    break
                seen_indexes.add(record_index)
                record_indexes.append(record_index)
            if truncated:
                break

        scored: list[tuple[int, float, int, str, str, dict[str, Any]]] = []
        for record_index in record_indexes:
            record = self.records[record_index]
            alias = str(record["fuzzy_normalized_alias"])
            distance = bounded_damerau_levenshtein(query, alias, edit_limit)
            if distance is None:
                continue
            similarity = 1.0 - (distance / max(len(query), len(alias)))
            if similarity < self.config.min_similarity:
                continue
            alias_type = str(record.get("alias_type") or "alias")
            official_rank = 0 if alias_type in {"name_zh", "name_en"} else 1
            entity_id = str(record.get("entity_id") or "")
            scored.append((distance, -similarity, official_rank, alias, entity_id, record))
        scored.sort(key=lambda item: item[:5])

        ordered_ids = tuple(dict.fromkeys(item[4] for item in scored if item[4]))
        get_many = getattr(self.repository, "get_entities_many", None)
        if callable(get_many):
            entities = get_many(ordered_ids)
        else:
            entities = {
                entity_id: entity
                for entity_id in ordered_ids
                if (entity := self.repository.get_entity(entity_id)) is not None
            }
        results: list[dict[str, Any]] = []
        for distance, negative_similarity, _, _, entity_id, record in scored:
            entity = entities.get(entity_id)
            if entity is None:
                continue
            if request.entity_types and entity.get("entity_type") not in request.entity_types:
                continue
            if not content_scope_allows(entity.get("is_dlc"), request.content_scope):
                continue
            results.append(
                {
                    "entity_id": entity_id,
                    "alias": str(record.get("alias") or ""),
                    "alias_type": str(record.get("alias_type") or "alias"),
                    # Separators and typography carry no spelling edit. A
                    # normalized equality must not disappear between SQL's
                    # literal lookup and the typo fallback.
                    "match_kind": "exact" if distance == 0 else "fuzzy",
                    "entity": entity,
                    "edit_distance": distance,
                    "similarity": -negative_similarity,
                    "fuzzy_candidate_count": len(record_indexes),
                    "fuzzy_candidate_truncated": truncated,
                }
            )
            if len(results) >= min(request.limit, self.config.max_results):
                break
        self.last_diagnostics = {
            "candidate_count": len(record_indexes),
            "candidate_truncated": truncated,
            "result_count": len(results),
        }
        return tuple(results)


__all__ = [
    "FuzzyAliasIndex",
    "FuzzyConfigError",
    "FuzzySearchConfig",
    "bounded_damerau_levenshtein",
    "normalize_fuzzy_text",
]

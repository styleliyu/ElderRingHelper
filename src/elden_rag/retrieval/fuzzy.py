"""Bounded typo-tolerant lookup over immutable entity names and aliases."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping
from array import array
from dataclasses import dataclass
import hashlib
from itertools import accumulate, chain
import json
import mmap
import os
from pathlib import Path
import struct
import sys
import tempfile
from typing import Any
import tomllib
import unicodedata

from elden_rag.retrieval.base import SearchRequest, content_scope_allows, current_reader, current_record
from elden_rag.retrieval.readers import AliasRows, FuzzyReader, ProjectionReader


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
            next_frontier.update([item[:index] + item[index + 1 :] for index in range(len(item))])
            if len(signatures) + len(next_frontier) >= limit:
                break
        remaining = limit - len(signatures)
        additions = set(sorted(next_frontier - signatures)[: remaining if remaining > 0 else 0])
        signatures.update(additions)
        frontier = additions
        if not frontier or len(signatures) >= limit:
            break
    return tuple(sorted(signatures, key=lambda item: (-len(item), item)))


class _PackedDeletionBuckets(Mapping[str, tuple[int, ...]]):
    """Sorted UTF-8 signatures and postings without a Python object per bucket."""

    def __init__(self, buckets: Mapping[str, list[int]]) -> None:
        sorted_keys = sorted(buckets)
        encoded_keys = [key.encode("utf-8") for key in sorted_keys]
        self._keys = bytearray(b"".join(encoded_keys))
        self._key_offsets = array("I", accumulate((len(key) for key in encoded_keys), initial=0))
        posting_lists = [buckets[key] for key in sorted_keys]
        self._postings = array("I", chain.from_iterable(posting_lists))
        self._posting_offsets = array("I", accumulate((len(items) for items in posting_lists), initial=0))

    def __len__(self) -> int:
        return len(self._key_offsets) - 1

    def write(self, path: Path, binding: dict[str, Any]) -> None:
        if getattr(self, "_mapped_path", None) == path.resolve():
            return  # An already verified immutable cache needs no rewrite.
        buffers = (bytes(self._keys), self._key_offsets.tobytes(), self._postings.tobytes(), self._posting_offsets.tobytes())
        payload = struct.pack("<4Q", *(len(value) for value in buffers)) + b"".join(buffers)
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
        try:
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        path.with_suffix(".json").write_text(json.dumps({**binding, "sha256": hashlib.sha256(payload).hexdigest()}), encoding="utf-8")

    @classmethod
    def read(cls, path: Path, binding: dict[str, Any], record_count: int) -> _PackedDeletionBuckets:
        metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        if not isinstance(metadata, dict) or any(metadata.get(key) != value for key, value in binding.items()) or sys.byteorder != "little":
            raise ValueError("fuzzy index binding differs")
        with path.open("rb") as handle:
            payload = memoryview(mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ))
        if hashlib.sha256(payload).hexdigest() != metadata.get("sha256"):
            raise ValueError("fuzzy index checksum differs")
        lengths = struct.unpack_from("<4Q", payload)
        if sum(lengths) + 32 != len(payload) or any(length % 4 for length in lengths[1:]):
            raise ValueError("invalid fuzzy index lengths")
        result = cls.__new__(cls)
        result._mapped_path = path.resolve()
        offset = 32
        for name, size in zip(("_keys", "_key_offsets", "_postings", "_posting_offsets"), lengths):
            value = payload[offset:offset+size]
            if name != "_keys":
                value = value.cast("I")
            setattr(result, name, value)
            offset += size
        # Vector serving already imports NumPy. Keep lexical-only installs dependency-free.
        np = sys.modules.get("numpy")
        if np is not None and hasattr(np, "frombuffer"):
            def decreasing(buffer: memoryview) -> bool:
                values = np.frombuffer(buffer, dtype="<u4")
                return bool((values[1:] < values[:-1]).any())

            postings = np.frombuffer(result._postings, dtype="<u4")
            out_of_range = bool(postings.size and int(postings.max()) >= record_count)
        else:
            def decreasing(buffer: memoryview) -> bool:
                return any(b < a for a, b in zip(buffer, buffer[1:]))

            out_of_range = max(result._postings, default=-1) >= record_count

        for offsets, size in ((result._key_offsets, len(result._keys)), (result._posting_offsets, len(result._postings))):
            if not offsets or offsets[0] != 0 or offsets[-1] != size or decreasing(offsets):
                raise ValueError("invalid fuzzy index offsets")
        if len(result._key_offsets) != len(result._posting_offsets) or out_of_range:
            raise ValueError("invalid fuzzy index postings")
        return result

    def __iter__(self) -> Iterator[str]:
        for index in range(len(self)):
            yield bytes(self._keys[self._key_offsets[index] : self._key_offsets[index + 1]]).decode("utf-8")

    def __getitem__(self, key: str) -> tuple[int, ...]:
        encoded = key.encode("utf-8")
        left, right = 0, len(self)
        while left < right:
            middle = (left + right) // 2
            value = bytes(self._keys[self._key_offsets[middle] : self._key_offsets[middle + 1]])
            if value < encoded:
                left = middle + 1
            elif value > encoded:
                right = middle
            else:
                return tuple(self._postings[self._posting_offsets[middle] : self._posting_offsets[middle + 1]])
        raise KeyError(key)


class FuzzyAliasIndex:
    """A SymSpell-style deletion index with hard candidate and bucket bounds."""

    def __init__(self, repository: FuzzyReader, config: FuzzySearchConfig) -> None:
        self.repository = repository
        self.config = config
        self.loaded_from_cache = False
        self._overlay_fuzzy = False
        self._base_deletions: Mapping[str, tuple[int, ...]] = {}
        self._base_index_to_record: dict[int, int] = {}
        self._delta_deletions: Mapping[str, tuple[int, ...]] = {}
        self._delta_index_to_record: tuple[int, ...] = ()
        self.records: tuple[dict[str, Any], ...] = ()
        self.deletions: Mapping[str, tuple[int, ...]] = {}
        self.last_diagnostics: dict[str, Any] = {
            "candidate_count": 0,
            "candidate_truncated": False,
            "result_count": 0,
        }
        if not config.enabled:
            return
        records: list[dict[str, Any]] = []
        buckets: dict[str, list[int]] = defaultdict(list)
        for source in repository.iter_alias_records():
            normalized = normalize_fuzzy_text(str(source.get("alias") or ""))
            if len(normalized) < config.min_query_length:
                continue
            record = {**source, "fuzzy_normalized_alias": normalized}
            records.append(record)
        self.records = tuple(records)
        database = getattr(repository, "database_path", None)
        manifest = getattr(repository, "manifest", {})
        self._cache_path = Path(database).parent / "fuzzy-index.bin" if database is not None else None
        self._cache_binding = {"format": "packed-deletions-v1", "build_id": getattr(repository, "build_id", None),
            "database_sha256": manifest.get("database_sha256"), "config_sha256": config.sha256,
            "records": len(records)}

        # Check overlay delta fuzzy cache first (shares base mmap deletions + tiny delta deletions!)
        if self._cache_path is not None and self._cache_path.with_name("fuzzy-overlay.json").is_file():
            try:
                if self._load_overlay_cache(self._cache_path.with_name("fuzzy-overlay.json")):
                    return
            except (OSError, ValueError, KeyError, struct.error, OverflowError):
                pass

        if self._cache_path is not None and self._cache_path.with_suffix(".json").is_file():
            try:
                self.deletions = _PackedDeletionBuckets.read(self._cache_path, self._cache_binding, len(records))
                self.loaded_from_cache = True
                return
            except (OSError, ValueError, KeyError, struct.error, OverflowError):
                # An optional acceleration artifact cannot change correctness.
                # Rebuild from the authoritative read-only aliases on mismatch.
                pass
        # Reinforcement/affinity members often share a spelling. Generate its
        # deletion variants once, retaining every concrete source record.
        spellings: dict[str, list[int]] = defaultdict(list)
        for index, record in enumerate(records):
            spellings[record["fuzzy_normalized_alias"]].append(index)
        for normalized, record_indexes in spellings.items():
            for signature in _delete_signatures(
                normalized,
                config.max_edit_distance,
                limit=config.max_delete_variants,
            ):
                buckets[signature].extend(record_indexes)
        for signature, indexes in buckets.items():
            # Restore original alias order before applying the original
            # per-entity cap, including interleaved spellings of one entity.
            if len(indexes) > 1:
                indexes.sort()
            if len(indexes) > config.max_bucket_size:
                counts: dict[str, int] = defaultdict(int)
                selected = []
                for index in indexes:
                    entity_id = str(records[index].get("entity_id") or "")
                    if counts[entity_id] < config.max_bucket_size:
                        selected.append(index)
                        counts[entity_id] += 1
                indexes = selected
            buckets[signature] = indexes
        self.deletions = _PackedDeletionBuckets(buckets)

    def _load_overlay_cache(self, meta_path: Path) -> bool:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("format") != "packed-deletions-overlay-v1":
            return False
        for k in ("build_id", "database_sha256", "config_sha256", "records"):
            if meta.get(k) != self._cache_binding.get(k):
                return False

        resolve = getattr(self.repository, "resolve_projection_base", None)
        if resolve is None:
            return False
        base_bin = resolve(str(meta["base_bin_path"]))
        base_binding = dict(meta["base_binding"])
        base_buckets = _PackedDeletionBuckets.read(base_bin, base_binding, int(base_binding["records"]))

        delta_bin = (meta_path.parent / str(meta["delta_bin_path"])).resolve()
        delta_binding = dict(meta["delta_binding"])
        delta_buckets = _PackedDeletionBuckets.read(delta_bin, delta_binding, int(delta_binding["records"]))

        base_pairs = meta["base_index_pairs"]
        delta_map = meta["delta_record_indices"]
        self._base_deletions = base_buckets
        self._base_index_to_record = {int(b_idx): int(r_idx) for b_idx, r_idx in base_pairs}
        self._delta_deletions = delta_buckets
        self._delta_index_to_record = tuple(int(r_idx) for r_idx in delta_map)
        self._overlay_fuzzy = True
        self.loaded_from_cache = True
        return True

    def write_cache(self) -> None:
        """Explicit offline build step; serving never writes into an index."""
        if self._cache_path is None or not isinstance(self.deletions, _PackedDeletionBuckets) or sys.byteorder != "little":
            raise ValueError("packed index requires a repository path and little-endian arrays")
        self.deletions.write(self._cache_path, self._cache_binding)

    def find(self, request: SearchRequest) -> tuple[dict[str, Any], ...]:
        query = normalize_fuzzy_text(request.normalized_query)
        if (not self.config.enabled or len(query) < self.config.min_query_length
                or (request.allowed_entity_ids is not None and not request.allowed_entity_ids)
                or not current_reader(self.repository)):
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
            if self._overlay_fuzzy:
                merged: list[int] = []
                for b_idx in self._base_deletions.get(signature, ()):
                    mapped = self._base_index_to_record.get(b_idx)
                    if mapped is not None:
                        merged.append(mapped)
                for d_idx in self._delta_deletions.get(signature, ()):
                    merged.append(self._delta_index_to_record[d_idx])
                if len(merged) > 1:
                    merged.sort()
                posting_iter = merged
            else:
                posting_iter = self.deletions.get(signature, ())
            for record_index in posting_iter:
                record = self.records[record_index]
                if request.allowed_entity_ids is not None and record.get("entity_id") not in request.allowed_entity_ids:
                    continue
                if request.entity_types and record.get("entity_type") not in request.entity_types:
                    continue
                if not content_scope_allows(record.get("is_dlc"), request.content_scope):
                    continue
                if record_index not in seen_indexes and not current_record(self.repository, record, record.get("entity_id")):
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
        if not ordered_ids:
            entities = {}
        elif callable(get_many):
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
            if not current_record(self.repository, record, entity_id) or not current_record(self.repository, entity, entity_id):
                continue
            if any(record.get(field) is not None and entity.get(field) != record[field]
                   for field in ("entity_type", "is_dlc")):
                continue
            name_field = record.get("alias_type")
            if (name_field in ("name_zh", "name_en") and name_field in entity
                    and normalize_fuzzy_text(str(entity[name_field] or "")) != record["fuzzy_normalized_alias"]):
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
        if not current_reader(self.repository):
            self.last_diagnostics = {"candidate_count": 0, "candidate_truncated": False, "result_count": 0}
            return ()
        self.last_diagnostics = {
            "candidate_count": len(record_indexes),
            "candidate_truncated": truncated,
            "result_count": len(results),
        }
        return tuple(results)


def prepare_overlay_fuzzy_index(
    repository: ProjectionReader,
    config: FuzzySearchConfig,
    *,
    base_repository: AliasRows,
    base_bin_path: Path,
) -> Path:
    """Build a compact delta fuzzy index sharing base_bin_path mmap deletions."""
    base_records: list[dict[str, Any]] = []
    for source in base_repository.iter_alias_records():
        normalized = normalize_fuzzy_text(str(source.get("alias") or ""))
        if len(normalized) < config.min_query_length:
            continue
        base_records.append({**source, "fuzzy_normalized_alias": normalized})
    base_key_to_idx: dict[tuple[str, str, str], int] = {}
    for idx, rec in enumerate(base_records):
        key = (str(rec.get("entity_id") or ""), str(rec.get("alias_type") or ""), str(rec["fuzzy_normalized_alias"]))
        base_key_to_idx.setdefault(key, idx)

    mod_records: list[dict[str, Any]] = []
    for source in repository.iter_alias_records():
        normalized = normalize_fuzzy_text(str(source.get("alias") or ""))
        if len(normalized) < config.min_query_length:
            continue
        mod_records.append({**source, "fuzzy_normalized_alias": normalized})

    base_index_pairs: list[list[int]] = []
    delta_record_indices: list[int] = []
    delta_spellings: dict[str, list[int]] = defaultdict(list)
    used_base_indices: set[int] = set()
    for mod_idx, rec in enumerate(mod_records):
        key = (str(rec.get("entity_id") or ""), str(rec.get("alias_type") or ""), str(rec["fuzzy_normalized_alias"]))
        b_idx = base_key_to_idx.get(key)
        if b_idx is not None and b_idx not in used_base_indices:
            used_base_indices.add(b_idx)
            base_index_pairs.append([b_idx, mod_idx])
        else:
            d_local_idx = len(delta_record_indices)
            delta_record_indices.append(mod_idx)
            delta_spellings[rec["fuzzy_normalized_alias"]].append(d_local_idx)

    delta_buckets: dict[str, list[int]] = defaultdict(list)
    for normalized, d_idxs in delta_spellings.items():
        for sig in _delete_signatures(normalized, config.max_edit_distance, limit=config.max_delete_variants):
            delta_buckets[sig].extend(d_idxs)
    for sig, idxs in delta_buckets.items():
        if len(idxs) > 1:
            idxs.sort()
        delta_buckets[sig] = idxs

    out_dir = repository.database_path.parent
    delta_bin_path = out_dir / "fuzzy-delta.bin"
    delta_binding = {
        "format": "packed-deletions-v1",
        "build_id": repository.build_id,
        "database_sha256": repository.manifest.get("database_sha256"),
        "config_sha256": config.sha256,
        "records": len(delta_record_indices),
    }
    _PackedDeletionBuckets(delta_buckets).write(delta_bin_path, delta_binding)

    base_meta = json.loads(base_bin_path.with_suffix(".json").read_text(encoding="utf-8"))
    base_binding = {k: base_meta[k] for k in ("format", "build_id", "database_sha256", "config_sha256", "records")}
    rel_base_bin = repository.relative_projection_base(base_bin_path)

    meta_path = out_dir / "fuzzy-overlay.json"
    meta = {
        "format": "packed-deletions-overlay-v1",
        "build_id": repository.build_id,
        "database_sha256": repository.manifest.get("database_sha256"),
        "config_sha256": config.sha256,
        "records": len(mod_records),
        "reused_count": len(base_index_pairs),
        "delta_count": len(delta_record_indices),
        "base_bin_path": rel_base_bin,
        "base_binding": base_binding,
        "delta_bin_path": delta_bin_path.name,
        "delta_binding": delta_binding,
        "base_index_pairs": base_index_pairs,
        "delta_record_indices": delta_record_indices,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return meta_path


FuzzyRetriever = FuzzyAliasIndex

__all__ = [
    "FuzzyAliasIndex",
    "FuzzyRetriever",
    "FuzzyConfigError",
    "FuzzySearchConfig",
    "bounded_damerau_levenshtein",
    "normalize_fuzzy_text",
    "prepare_overlay_fuzzy_index",
]

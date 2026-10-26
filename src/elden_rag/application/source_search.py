"""Local source-document retrieval before canonical entity resolution.

Raw sources and text layers stay separate. Related name/description records are
retrieval candidates, never a claim about which layer is effective in the game.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
from threading import RLock
from typing import Any
from urllib.parse import quote

from elden_rag.retrieval.fuzzy import (
    FuzzySearchConfig, bounded_damerau_levenshtein, normalize_fuzzy_text,
)
from elden_rag.storage.fts_builder import load_lexical_config


_TABLE = re.compile(r"^(.+?)(Name|Caption|Info2?|Effect|Dialog)(_dlc\d+)?\.fmg(?:\.xml)?$")
_DESCRIPTION = re.compile(r"什么|怎么|怎样|如何|为何|哪[个种些把件里]|[？?，,。！!]|召唤|提升|增加|恢复|附加|受到|重攻击|伤害|抵抗|能够|可以|会让|能让|能使|能在|能用|能将|能把|能给|能叫|会在|会用|的")


class SourceSearchRequestError(ValueError):
    """Invalid caller input, distinct from source or encoder failures."""


def _body(row: dict[str, Any], kind: str) -> str:
    if kind == "Name":
        return ""
    text = str(row["text"])
    lines = text.split("\n", 2)
    if len(lines) == 3 and lines[0].startswith("法魂整合包原文（版本标记 ") and lines[1] == row["title"]:
        text = lines[2]
    return text.strip()


def _grams(value: str) -> set[str]:
    return {value[index:index + 2] for index in range(len(value) - 1)}


@dataclass(frozen=True, slots=True)
class _Record:
    chunk_id: str
    title: str
    normalized_title: str
    body: str
    normalized_body: str
    kind: str
    groups: tuple[tuple[str, ...], ...]


class _LazyEncoder:
    def __init__(self, factory: Callable[[], Any]) -> None:
        self._factory = factory
        self._encoder: Any = None

    def encode(self, *args: Any, **kwargs: Any) -> Any:
        if self._encoder is None:
            self._encoder = self._factory()
        return self._encoder.encode(*args, **kwargs)


class SourceSearchService:
    """Own one pinned repository, vector store and encoder for a local session.

    Query/close operations are serialized because the tokenizer and the body
    projection are shared. No result cache or cross-dataset fallback is used.
    """

    def __init__(self, repository: Any, store: Any, adapter: Any, *, dataset_id: str,
                 lexical: Any, fuzzy: FuzzySearchConfig, cache_root: Path | None = None) -> None:
        self.repository, self.store, self.adapter = repository, store, adapter
        self.dataset_id, self.lexical, self.fuzzy = dataset_id, lexical, fuzzy
        self.build_id = repository.build_id
        self._lock = RLock()
        self._closed = False
        self.projection_cache_status = "disabled"
        self._records: dict[str, _Record] = {}
        self._groups: dict[tuple[str, ...], list[str]] = defaultdict(list)
        self._names: dict[str, list[str]] = defaultdict(list)
        self._characters: dict[str, set[str]] = defaultdict(set)
        self._body_frequency: Counter[str] = Counter()
        self._body_index = sqlite3.connect(":memory:", check_same_thread=False)
        try:
            if store.build_id != self.build_id:
                raise ValueError("source repository and vector build differ")
            cache_base = Path(cache_root).resolve() if cache_root is not None else None
            cache = (cache_base / f"source-v1-{self.build_id}-{lexical.candidate_id}").resolve() if cache_base is not None else None
            if cache is not None and not cache.is_relative_to(cache_base):
                raise ValueError("projection cache path escaped cache root")
            if cache is not None and self._load_projection(cache):
                self.projection_cache_status = "hit"
            else:
                self._prepare_sources()
                if cache is not None:
                    self.projection_cache_status = "built" if self._save_projection(cache) else "bypassed_existing"
            self._prepare_lookups()
        except Exception:
            self._body_index.close()
            raise

    @classmethod
    def open(cls, dataset_root: Path | str, *, cache_root: Path | None = None) -> SourceSearchService:
        from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
        from elden_rag.storage import ReadOnlyRepository
        from elden_rag.storage.vector_store import NumpyVectorStore

        root = Path(dataset_root).resolve()
        metadata = json.loads((root / "dataset.json").read_text(encoding="utf-8"))
        settings = json.loads((root / "embedding-config.json").read_text(encoding="utf-8"))
        dataset_id = metadata["dataset_id"]
        if not isinstance(dataset_id, str) or not dataset_id:
            raise ValueError("dataset_id must be a nonempty string")
        repository = ReadOnlyRepository.open_current(root / "rag")
        store = None
        try:
            vector_path = (root / metadata["vector_manifest"]).resolve()
            if not vector_path.is_relative_to(root) or vector_path.parent != repository.database_path.parent / "hybrid":
                raise ValueError("source vector manifest is outside its selected build")
            store = NumpyVectorStore.open(vector_path)
            if metadata["rag_build_id"] != repository.build_id:
                raise ValueError("dataset metadata and repository build differ")
            if store.manifest["database_sha256"] != repository.manifest["database_sha256"]:
                raise ValueError("vectors are not bound to the selected source database")
            if any(store.manifest[key] != settings[key] for key in ("candidate", "protocol")):
                raise ValueError("source embedding configuration differs from the vector index")
            candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
            protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
            adapter = _LazyEncoder(lambda: OnnxEmbeddingAdapter(candidate, protocol,
                runtime_manifest_path=(root / settings["runtime_manifest_path"]).resolve()))
            project = Path(__file__).resolve().parents[3]
            return cls(repository, store, adapter, dataset_id=dataset_id,
                lexical=load_lexical_config(project / "config/rag/lexical.toml").selected_candidate,
                fuzzy=FuzzySearchConfig.from_toml(project / "config/rag/fuzzy.toml"),
                cache_root=cache_root if cache_root is not None else project / "artifacts/rag/source-query-cache")
        except Exception:
            if store is not None:
                store.close()
            repository.close()
            raise

    def _prepare_sources(self) -> None:
        tokenizer = self.lexical.tokenizer.replace("'", "''")
        self._body_index.execute(f"CREATE VIRTUAL TABLE bodies USING fts5(chunk_id UNINDEXED, tokens, tokenize='{tokenizer}')")
        bodies = []
        for row in self.repository.iter_chunks():
            sources = row.get("sources")
            if sources is None:
                sources = json.loads(row["sources_json"])
            if not sources or any(source["dataset"] != self.dataset_id for source in sources):
                raise ValueError("source document is not bound to the requested dataset")
            groups = []
            kinds = []
            for source in sources:
                match = _TABLE.fullmatch(source.get("table") or "")
                if match:
                    family, kind, layer = match.groups()
                    kinds.append(kind)
                    parent = str(PurePosixPath(source["file"].replace("\\", "/")).parent)
                    groups.extend((self.dataset_id, row["language"], parent, family, layer or "base", str(key))
                                  for key in source["record_ids"])
            kind = kinds[0] if kinds and len(set(kinds)) == 1 else "Text"
            body = _body(row, kind)
            record = _Record(row["chunk_id"], row["title"], normalize_fuzzy_text(row["title"]),
                             body, normalize_fuzzy_text(body), kind, tuple(groups))
            if record.chunk_id in self._records:
                raise ValueError("duplicate source chunk address")
            self._records[record.chunk_id] = record
            if body:
                self._body_frequency.update(_grams(record.normalized_body))
                bodies.append((record.chunk_id, self.lexical.index_text("", body)))
        if set(self._records) != set(self.store.chunk_ids):
            raise ValueError("source projection does not cover exactly the selected vectors")
        self._body_index.executemany("INSERT INTO bodies VALUES (?, ?)", bodies)
        self._body_index.commit()
    def _prepare_lookups(self) -> None:
        for record in self._records.values():
            for group in record.groups:
                self._groups[group].append(record.chunk_id)
            if record.kind == "Name":
                self._names[record.normalized_title].append(record.chunk_id)
        for name in self._names:
            for character in set(name):
                self._characters[character].add(name)

    def _cache_binding(self) -> dict[str, str]:
        return {"version": "source-v1", "dataset_id": self.dataset_id, "build_id": self.build_id,
                "database_sha256": self.repository.manifest["database_sha256"],
                "lexical_candidate": self.lexical.candidate_id, "tokenizer": self.lexical.tokenizer}

    def _load_projection(self, root: Path) -> bool:
        connection = None
        try:
            data = json.loads((root / "records.json").read_text(encoding="utf-8"))
            if data["binding"] != self._cache_binding():
                return False
            records = {}
            for values in data["records"]:
                if len(values) != 7 or not all(isinstance(value, str) for value in values[:6]):
                    return False
                record = _Record(*values[:6], tuple(tuple(group) for group in values[6]))
                if any(len(group) != 6 or group[0] != self.dataset_id for group in record.groups):
                    return False
                if record.chunk_id in records:
                    return False
                records[record.chunk_id] = record
            if set(records) != set(self.store.chunk_ids):
                return False
            frequency = Counter(data["body_frequency"])
            if any(not isinstance(value, int) or value < 1 for value in frequency.values()):
                return False
            uri = "file:" + quote((root / "bodies.sqlite3").as_posix(), safe="/:%") + "?mode=ro"
            connection = sqlite3.connect(uri, uri=True, check_same_thread=False)
            connection.execute("PRAGMA query_only=ON")
            if connection.execute("SELECT count(*) FROM bodies").fetchone()[0] != sum(bool(record.body) for record in records.values()):
                return False
            self._body_index.close()
            self._body_index = connection
            connection = None
            self._records = records
            self._body_frequency = frequency
            return True
        except (OSError, ValueError, KeyError, IndexError, TypeError, sqlite3.Error):
            return False
        finally:
            if connection is not None:
                connection.close()

    def _save_projection(self, root: Path) -> bool:
        # A disposable projection lives outside the read-only dataset. Existing
        # cache directories are never overwritten; invalid ones use an in-memory
        # rebuild until separately cleared. Source/index validation still fails closed.
        root.parent.mkdir(parents=True, exist_ok=True)
        if root.exists():
            return False
        with tempfile.TemporaryDirectory(prefix=".source-v1-", dir=root.parent) as temporary:
            path = Path(temporary).resolve()
            if not path.is_relative_to(root.parent.resolve()):
                raise ValueError("projection temporary path escaped cache root")
            records = [(row.chunk_id, row.title, row.normalized_title, row.body, row.normalized_body, row.kind, row.groups)
                       for row in self._records.values()]
            with (path / "records.json").open("w", encoding="utf-8") as stream:
                json.dump({"binding": self._cache_binding(), "records": records,
                           "body_frequency": dict(self._body_frequency)}, stream, ensure_ascii=False, separators=(",", ":"))
            with closing(sqlite3.connect(path / "bodies.sqlite3")) as target:
                self._body_index.backup(target)
            try:
                os.replace(path, root)
                return True
            except OSError:
                if not root.is_dir():
                    raise
                return False

    def _name_matches(self, query: str) -> tuple[list[str], str]:
        if query in self._names:
            return [query], "exact"
        matches = [name for name in self._names if len(query) >= 2 and query in name]
        if matches:
            return sorted(matches, key=lambda name: (not name.startswith(query), len(name), name)), "partial"
        config = self.fuzzy
        if not config.enabled or len(query) < config.min_query_length:
            return [], "none"
        limit = 1 if len(query) <= config.short_query_length else config.max_edit_distance
        candidates: set[str] = set()
        for character in set(query):
            candidates.update(self._characters.get(character, ()))
        grams = _grams(query)
        digits = re.findall(r"\d+", query)
        candidates = {name for name in candidates if abs(len(name) - len(query)) <= limit
                      and re.findall(r"\d+", name) == digits}
        ordered = sorted(candidates, key=lambda name: (-len(grams & _grams(name)), abs(len(name) - len(query)), name))
        scored = []
        for name in ordered[:config.max_candidates]:
            distance = bounded_damerau_levenshtein(query, name, limit)
            if distance is not None and 1 - distance / max(len(query), len(name)) >= config.min_similarity:
                scored.append((distance, name))
        return [name for _, name in sorted(scored)[:config.max_results]], "fuzzy" if scored else "none"

    def _with_descriptions(self, scores: dict[str, float]) -> dict[str, float]:
        expanded = dict(scores)
        for key, score in scores.items():
            for group in self._records[key].groups:
                for companion in self._groups[group]:
                    expanded[companion] = max(expanded.get(companion, 0), score)
        return expanded

    def search(self, query: str, *, limit: int = 8) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip():
            raise SourceSearchRequestError("query must be a nonempty string")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise SourceSearchRequestError("limit must be between 1 and 100")
        with self._lock:
            if self._closed:
                raise RuntimeError("source search session is closed")
            return self._search(query.strip(), limit)

    def _search(self, query: str, limit: int) -> dict[str, Any]:
        normalized = normalize_fuzzy_text(query)
        description = bool(_DESCRIPTION.search(query))
        names, match_kind = self._name_matches(normalized) if normalized in self._names or not description else ([], "none")
        channels = {"bm25_candidates": 0, "vector_candidates": 0, "name_matches": len(names)}
        if names:
            scores = {key: 1 / (60 + rank) for rank, name in enumerate(names, 1) for key in self._names[name]}
            route = "name"
        else:
            match = self.lexical.match_query(query)
            lexical_ids = [row[0] for row in self._body_index.execute(
                "SELECT chunk_id FROM bodies WHERE bodies MATCH ? ORDER BY bm25(bodies), chunk_id LIMIT 80", (match,))] if match else []
            channels["bm25_candidates"] = len(lexical_ids)
            literal = [key for key in lexical_ids if normalized and normalized in self._records[key].normalized_body]
            if not description and not literal:
                return self._response(query, [], channels, "no_match", "none")
            vector_ids = []
            if not literal:
                import numpy as np
                vector = self.adapter.encode([query], is_query=True, batch_size=1)
                similarities = self.store.vectors @ vector[0]
                indices = np.lexsort((np.arange(len(similarities)), -similarities))[:80]
                vector_ids = [self.store.chunk_ids[int(index)] for index in indices]
                channels["vector_candidates"] = len(vector_ids)
            scores: dict[str, float] = {}
            for ids in (lexical_ids, vector_ids):
                for rank, key in enumerate(ids, 1):
                    scores[key] = scores.get(key, 0) + 1 / (60 + rank)
            route = "literal" if literal else "description"
        scores = self._with_descriptions(scores)
        grams = _grams(normalized)
        # Corpus-derived IDF rewards multiple specific body features. Name and
        # package boilerplate never count as support for descriptive conditions.
        weights = {term: math.log((len(self._records) + 1) / (self._body_frequency[term] + 1)) + 1 for term in grams}
        def order(key: str) -> tuple[Any, ...]:
            record = self._records[key]
            if route == "name":
                return (bool(record.body), record.kind == "Caption", scores[key], key)
            supported = grams & _grams(record.normalized_body)
            return (bool(normalized and normalized in record.normalized_body), bool(record.body),
                    sum(weights[term] for term in supported), scores[key], record.kind == "Caption", key)
        ranked = sorted(scores, key=order, reverse=True)
        if route != "name":
            ranked = [key for key in ranked if self._records[key].body and grams & _grams(self._records[key].normalized_body)]
        results = []
        for key in ranked[:limit]:
            row = self.repository.get_chunk(key)
            if row is None:
                raise ValueError("selected source evidence disappeared")
            sources = row.get("sources")
            if sources is None:
                sources = json.loads(row["sources_json"])
            results.append({"dataset_id": self.dataset_id, "chunk_id": key, "title": row["title"], "text": row["text"],
                "sources": sources, "layer_resolution": "deferred", "score": scores[key],
                "evidence_kind": "description" if self._records[key].body else "name_only"})
        return self._response(query, results, channels, "matched" if results else "no_match", match_kind if route == "name" else route)

    def _response(self, query: str, results: list[dict[str, Any]], channels: dict[str, int], status: str, route: str) -> dict[str, Any]:
        return {"dataset_id": self.dataset_id, "build_id": self.build_id, "query": query, "status": status,
            "results": results, "channels": channels, "match_kind": route,
            "message": "未找到能够支持此查询的来源原文。" if status == "no_match" else "已找到来源原文。",
            "note": "文本层覆盖关系尚未判定；名称与说明按同来源表族/ID/层补取，不代表全部查询条件或当前游戏生效值已经核验。"}

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._records.clear()
                self._groups.clear()
                self._names.clear()
                self._characters.clear()
                self._body_frequency.clear()
                self.adapter = None
                try:
                    self._body_index.close()
                finally:
                    try:
                        self.store.close()
                    finally:
                        self.repository.close()

    def __enter__(self) -> SourceSearchService:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

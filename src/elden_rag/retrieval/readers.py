"""Read contracts for ranking channels. Implementations are supplied by the caller."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Protocol


Row = dict[str, Any]


class AliasLookup(Protocol):
    @property
    def build_id(self) -> str: ...

    def find_alias_matches(
        self, alias: str, *, limit: int = ..., entity_types: tuple[str, ...] = ...,
        content_scope: str = ..., allowed_entity_ids: frozenset[str] | None = ...,
    ) -> tuple[Row, ...]: ...


class ExactReader(AliasLookup, Protocol):
    def get_entity(self, entity_id: str) -> Row | None: ...

    def chunks_for_entity(self, entity_id: str, *, limit: int = ...) -> tuple[Row, ...]: ...


class BM25Reader(AliasLookup, Protocol):
    def iter_aliases(self) -> Iterable[str]: ...

    def search_chunks_fts(
        self, match_query: str, *, limit: int = ..., entity_types: tuple[str, ...] = ...,
        content_scope: str = ..., entity_ids: tuple[str, ...] = ...,
        allowed_entity_ids: frozenset[str] | None = ...,
    ) -> tuple[Row, ...]: ...


class AliasRows(Protocol):
    def iter_alias_records(self) -> Iterable[Row]: ...


class ProjectionReader(AliasRows, Protocol):
    @property
    def build_id(self) -> str: ...

    @property
    def database_path(self) -> Path: ...

    @property
    def manifest(self) -> Mapping[str, Any]: ...

    def resolve_projection_base(
        self, raw_path: str, *, sha256: str | None = ..., mount_context: Any | None = ...,
    ) -> Path: ...

    def relative_projection_base(self, path: Path) -> str: ...


class FuzzyReader(ProjectionReader, Protocol):
    def get_entity(self, entity_id: str) -> Row | None: ...


class StructuredReader(ProjectionReader, Protocol):
    def iter_entities(self) -> Iterable[Row]: ...

    def iter_facts(self) -> Iterable[Row]: ...

    def iter_acquisitions(self) -> Iterable[Row]: ...

    def iter_stats(self) -> Iterable[Row]: ...

    def entities_citing_any(self, references: Mapping[str, tuple[Row, ...]]) -> frozenset[str]: ...

    def facts_for_entities(self, entity_ids: Iterable[str]) -> dict[str, tuple[Row, ...]]: ...

    def stats_for_entities(self, entity_ids: Iterable[str]) -> dict[str, tuple[Row, ...]]: ...

    def registered_fact_sources(self, refs: tuple[Row, ...]) -> tuple[Row, ...]: ...

"""Compatibility exports for reviewed relation adjacency repositories."""

from elden_rag.storage.repository import (
    ReadOnlyRepository,
    RepositoryVersionError,
    SQLiteRepository,
)

__all__ = ["ReadOnlyRepository", "RepositoryVersionError", "SQLiteRepository"]

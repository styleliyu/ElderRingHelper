"""Offline SQLite projection and read-only runtime access for P1/P2."""

from elden_rag.storage.repository import (
    ReadOnlyRepository,
    RepositoryVersionError,
    SQLiteRepository,
)
from elden_rag.storage.detail_repository import (
    CraftingReadOnlyRepository,
    DetailReadOnlyRepository,
    DetailRepository,
    RecipeReadOnlyRepository,
    SchemaV2Repository,
)
from elden_rag.storage.vector_store import (
    VectorBuildResult,
    VectorDependencyError,
    VectorHit,
    VectorIndexBuilder,
    NumpyVectorBuildResult,
    NumpyVectorIndexBuilder,
    P22NumpyVectorIndexBuilder,
    NumpyP22VectorIndexBuilder,
    NumpyVectorStore,
    FlatQdrantBuildResult,
    FlatQdrantIndexBuilder,
    FlatQdrantVectorStore,
    FlatPayloadQdrantStore,
    FlatQdrantStore,
    VectorStore,
    VectorStoreError,
    VectorStoreIntegrityError,
    build_p22_vector_index_from_repository,
    build_vector_index_from_repository,
    collection_name,
    point_id,
)

_FTS_BUILDER_EXPORTS = frozenset({
    "FTSBuildStats",
    "FTSConfigError",
    "LexicalConfig",
    "aliases_lexicon",
    "build_fts_index",
    "create_fts_table",
    "fts_query",
    "load_lexical_config",
})

_SQLITE_BUILDER_EXPORTS = frozenset({
    "BuildInputError",
    "BuildIntegrityError",
    "SQLiteBuildManifest",
    "SQLiteBuildResult",
    "SQLiteBuilder",
    "build_sqlite",
})

_DETAIL_BUILDER_EXPORTS = frozenset({
    "CraftingDetailSQLiteBuilder",
    "CraftingSQLiteBuilder",
    "DETAIL_QUALITY_SCHEMA_VERSION",
    "DetailDataQualityReport",
    "DetailSQLiteBuildManifest",
    "DetailSQLiteBuildResult",
    "DetailSQLiteBuilder",
    "RecipeSQLiteBuilder",
    "activate_detail_build",
    "build_crafting_sqlite",
    "build_detail_sqlite",
    "build_recipe_sqlite",
})


def __getattr__(name: str):
    if name in _FTS_BUILDER_EXPORTS:
        from elden_rag.storage import fts_builder

        return getattr(fts_builder, name)
    if name in _SQLITE_BUILDER_EXPORTS:
        from elden_rag.storage import sqlite_builder

        return getattr(sqlite_builder, name)
    if name in _DETAIL_BUILDER_EXPORTS:
        from elden_rag.storage import detail_builder

        return getattr(detail_builder, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "BuildInputError",
    "BuildIntegrityError",
    "FTSBuildStats",
    "FTSConfigError",
    "LexicalConfig",
    "ReadOnlyRepository",
    "RepositoryVersionError",
    "SQLiteRepository",
    "DETAIL_QUALITY_SCHEMA_VERSION",
    "DetailDataQualityReport",
    "DetailSQLiteBuildManifest",
    "DetailSQLiteBuildResult",
    "DetailSQLiteBuilder",
    "CraftingDetailSQLiteBuilder",
    "CraftingSQLiteBuilder",
    "RecipeSQLiteBuilder",
    "activate_detail_build",
    "build_crafting_sqlite",
    "build_detail_sqlite",
    "build_recipe_sqlite",
    "DetailReadOnlyRepository",
    "DetailRepository",
    "CraftingReadOnlyRepository",
    "RecipeReadOnlyRepository",
    "SchemaV2Repository",
    "SQLiteBuildManifest",
    "SQLiteBuildResult",
    "SQLiteBuilder",
    "build_sqlite",
    "VectorBuildResult",
    "VectorDependencyError",
    "VectorHit",
    "VectorIndexBuilder",
    "NumpyVectorBuildResult",
    "NumpyVectorIndexBuilder",
    "P22NumpyVectorIndexBuilder",
    "NumpyP22VectorIndexBuilder",
    "NumpyVectorStore",
    "FlatQdrantBuildResult",
    "FlatQdrantIndexBuilder",
    "FlatQdrantVectorStore",
    "FlatPayloadQdrantStore",
    "FlatQdrantStore",
    "VectorStore",
    "VectorStoreError",
    "VectorStoreIntegrityError",
    "build_p22_vector_index_from_repository",
    "build_vector_index_from_repository",
    "collection_name",
    "point_id",
    "aliases_lexicon",
    "build_fts_index",
    "create_fts_table",
    "fts_query",
    "load_lexical_config",
]

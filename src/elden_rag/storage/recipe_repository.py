"""Compatibility exports for schema-v2 recipe reads."""

from elden_rag.storage.detail_repository import (  # noqa: F401
    CraftingReadOnlyRepository,
    DetailReadOnlyRepository,
    RecipeReadOnlyRepository,
)

__all__ = [
    "CraftingReadOnlyRepository",
    "DetailReadOnlyRepository",
    "RecipeReadOnlyRepository",
]

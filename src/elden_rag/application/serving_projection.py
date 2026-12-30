"""Prepare source-bound catalog and search projections outside request serving."""
from pathlib import Path

from elden_rag.application.catalog import CatalogService
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.serving_builder import stage


def prepare_catalog(root: Path, *, detail: bool = False) -> Path:
    repository_type = DetailReadOnlyRepository if detail else ReadOnlyRepository
    with repository_type.open_current(root) as repository, stage(repository, detail=detail):
        catalog = CatalogService(repository, use_prepared=False)
        try:
            return catalog.write_projection()
        finally:
            catalog.close()


def prepare_search(root: Path) -> Path:
    with ReadOnlyRepository.open_current(root) as repository, stage(repository):
        search = StructuredRetriever(repository, use_prepared=False)
        return search.write_projection()

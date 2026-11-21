"""Prepare source-bound catalog and search projections outside request serving."""
from pathlib import Path

from elden_rag.application.catalog import CatalogService
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.serving_reads import prepare as prepare_reads


def prepare_catalog(root: Path, *, detail: bool = False) -> Path:
    repository_type = DetailReadOnlyRepository if detail else ReadOnlyRepository
    with repository_type.open_current(root) as repository:
        catalog = CatalogService(repository, use_prepared=False)
        try:
            path = catalog.write_projection()
            prepare_reads(repository, detail=detail)
            return path
        finally:
            catalog.close()


def prepare_search(root: Path) -> Path:
    with ReadOnlyRepository.open_current(root) as repository:
        search = StructuredRetriever(repository, use_prepared=False)
        path = search.write_projection()
        prepare_reads(repository)
        return path

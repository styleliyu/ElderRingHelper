"""Prepare a version-bound catalog projection before starting the service."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from elden_rag.application.catalog import CatalogService
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage.serving_reads import prepare as prepare_reads


def prepare(root: Path, *, detail: bool = False) -> Path:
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--detail', action='store_true')
    parser.add_argument('--search-root', type=Path, help='also prepare structured search for this selected RAG root')
    args = parser.parse_args()
    report = {'catalog': str(prepare(args.root.resolve(), detail=args.detail))}
    if args.search_root is not None:
        report['structured_search'] = str(prepare_search(args.search_root.resolve()))
    print(json.dumps(report))

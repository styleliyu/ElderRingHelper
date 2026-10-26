"""Prepare a validated, read-only typo index for an already built dataset."""
from __future__ import annotations

import argparse
from pathlib import Path
import time

from elden_rag.retrieval.fuzzy import FuzzyAliasIndex, FuzzySearchConfig
from elden_rag.storage import ReadOnlyRepository


def prepare(root: Path, config: Path) -> None:
    started = time.perf_counter()
    with ReadOnlyRepository.open_current(root) as repository:
        index = FuzzyAliasIndex(repository, FuzzySearchConfig.from_toml(config))
        index.write_cache()
        print(f"{repository.build_id}: {len(index.records)} aliases, {len(index.deletions)} buckets, "
              f"{time.perf_counter() - started:.2f}s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rag-root", required=True, type=Path)
    parser.add_argument("--config", default=Path("config/rag/fuzzy.toml"), type=Path)
    arguments = parser.parse_args()
    prepare(arguments.rag_root, arguments.config)

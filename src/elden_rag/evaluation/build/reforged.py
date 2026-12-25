"""Offline Reforged packaging. A completed build never mutates the active registry."""
from __future__ import annotations

from pathlib import Path

from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.build.package import build_package
from elden_rag.ingest.reforged import load_transfer
from elden_rag.ingest.reforged_store import import_transfer


def build_reforged(source: Path, output: Path, *, base: Publication, vectors: dict | None = None) -> dict:
    transfer = load_transfer(source, base=base)
    return build_package(
        source, output, populate=lambda db: import_transfer(db, transfer), purpose=transfer.manifest.purpose,
        transfer_sha256=transfer.digest, category="法环重铸词条", chunk_version="reforged-v1",
        base=base, vectors=vectors,
    )

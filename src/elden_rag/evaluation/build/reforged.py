"""Offline Reforged packaging. A completed build never mutates the active registry."""
from __future__ import annotations

from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.baseline.inputs import digest, write
from elden_rag.evaluation.build.derived import PROJECT_ROOT, build_vector_index, prepare_fuzzy
from elden_rag.ingest.knowledge import create_store
from elden_rag.ingest.reforged import DATASET_ID, load_transfer
from elden_rag.ingest.reforged_store import import_transfer
from elden_rag.storage.snapshot_writer import write_snapshot_pair


def build_reforged(source: Path, output: Path, *, base: Publication, vectors: dict | None = None) -> dict:
    output, source = output.resolve(), source.resolve()
    if output.exists():
        raise FileExistsError("select a fresh package directory")
    if output.is_relative_to(source):
        raise ValueError("keep build outputs outside the reviewed extract")
    transfer = load_transfer(source, base=base)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        root = Path(staging) / "package"
        root.mkdir()
        try:
            with create_store(root / "standard.sqlite3") as db:
                writer, snapshot, counts = import_transfer(db, transfer)
                release = writer.pub.identity.release
                rag, detail = write_snapshot_pair(
                    root, snapshot=snapshot, dataset_id=DATASET_ID, release_version=release,
                    data_version=f"sha256:{transfer.digest}", category_label="法环重铸词条",
                    chunk_version="reforged-v1", bindings={"transfer_sha256": transfer.digest},
                )
                publication = writer.bind(rag["database_sha256"], detail["database_sha256"])
        except sqlite3.IntegrityError as exc:
            raise ValueError("conflicting or unbound standard records") from exc
        prepare_search(root / "rag")
        prepare_fuzzy(root / "rag", PROJECT_ROOT / "config/rag/fuzzy.toml")
        prepare_catalog(root / "detail", detail=True)
        if vectors is not None:
            build_vector_index(root / "rag", release, DATASET_ID, vectors)
        write(root / "publication.json", publication.model_dump())
        report = dict(purpose=transfer.manifest.purpose, transfer_sha256=transfer.digest,
                      baseline=base.model_dump(mode="json"), hybrid=vectors is not None,
                      rag_build_id=rag["active_build_id"], detail_build_id=detail["active_build_id"],
                      files={p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()},
                      **counts)
        write(root / "report.json", report)
        root.rename(output)
    return report

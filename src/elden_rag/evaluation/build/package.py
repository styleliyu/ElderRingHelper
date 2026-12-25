"""Stage the standard store and both serving projections as one immutable local package."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.baseline.inputs import digest, write
from elden_rag.evaluation.build.derived import PROJECT_ROOT, build_vector_index, prepare_fuzzy
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.storage.guide_snapshot import write_guide_snapshot_pair
from elden_rag.storage.snapshot_writer import write_snapshot_pair


def require_private_output(path: Path) -> None:
    resolved = path.resolve()
    project = next((p for p in resolved.parents if (p / ".git").exists()), None)
    if project is None or not resolved.is_relative_to(project / "artifacts" / "rag"):
        raise ValueError("select a new private output under artifacts/rag")
    require_ignored(resolved, project)
    if resolved.exists():
        raise FileExistsError("output already exists")


def build_package(
    source: Path, output: Path, *, populate: Callable[[sqlite3.Connection], tuple[Writer, dict, dict]],
    purpose: str, transfer_sha256: str, category: str, chunk_version: str,
    base: Publication | None, vectors: dict | None,
) -> dict:
    output, source = output.resolve(), source.resolve()
    if output.exists():
        raise FileExistsError("select a fresh package directory")
    if output.is_relative_to(source):
        raise ValueError("keep build outputs outside the reviewed extract")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        root = Path(staging) / "package"
        root.mkdir()
        try:
            with create_store(root / "standard.sqlite3") as db:
                writer, snapshot, counts = populate(db)
                dataset = writer.pub.identity.dataset
                release = writer.pub.identity.release
                project = write_guide_snapshot_pair if "guide_links" in snapshot else write_snapshot_pair
                rag, detail = project(
                    root, snapshot=snapshot, dataset_id=dataset, release_version=release,
                    data_version=f"sha256:{transfer_sha256}", category_label=category,
                    chunk_version=chunk_version, bindings={"transfer_sha256": transfer_sha256},
                )
                publication = writer.bind(rag["database_sha256"], detail["database_sha256"])
        except sqlite3.IntegrityError as exc:
            raise ValueError("conflicting or unbound standard records") from exc
        prepare_search(root / "rag")
        prepare_fuzzy(root / "rag", PROJECT_ROOT / "config/rag/fuzzy.toml")
        prepare_catalog(root / "detail", detail=True)
        if vectors is not None:
            build_vector_index(root / "rag", release, dataset, vectors)
        write(root / "publication.json", publication.model_dump())
        report = dict(purpose=purpose, transfer_sha256=transfer_sha256,
                      baseline=base.model_dump(mode="json") if base else None, hybrid=vectors is not None,
                      rag_build_id=rag["active_build_id"], detail_build_id=detail["active_build_id"],
                      files={p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()},
                      **counts)
        write(root / "report.json", report)
        root.rename(output)
    return report

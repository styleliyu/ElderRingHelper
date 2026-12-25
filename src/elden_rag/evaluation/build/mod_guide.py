"""Build and rehearse an independent, text-only guide in a new v2 registry."""
from __future__ import annotations

from pathlib import Path

from elden_rag.domain.dataset import Publication
from elden_rag.domain.guide import guide_id
from elden_rag.evaluation.baseline.inputs import write
from elden_rag.evaluation.build.package import build_package
from elden_rag.evaluation.build.registration import (
    CheckedPackage,
    load_registry,
    stage_checked,
    verify_package,
    withdraw_dataset,
)
from elden_rag.evaluation.guide_release import GuidePin
from elden_rag.ingest.mod_guide import Guide, load_guide
from elden_rag.ingest.mod_guide_store import import_guide
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import ReadOnlyRepository


def build_guide(source: Path, output: Path, *, vectors: dict | None = None) -> dict:
    guide = load_guide(source)
    return build_package(
        source, output, populate=lambda db: import_guide(db, guide), purpose=guide.manifest.purpose,
        transfer_sha256=guide.digest, category=guide.manifest.label, chunk_version=guide.manifest.format,
        base=None, vectors=vectors,
    )


def _verify(directory: Path, guide: Guide, approval: str | None) -> CheckedPackage:
    package = verify_package(directory, approval=approval, base=None, purpose=guide.manifest.purpose,
                             release=guide.manifest.release, transfer_sha256=guide.digest)
    if approval is not None:
        if not package.report["hybrid"] or package.report["entities"] != len(guide.rows):
            raise ValueError("guide release requires a complete hybrid package")
        with ReadOnlyRepository.open_current(package.directory / "rag") as repository:
            if not StructuredRetriever(repository, use_prepared=True).prepared:
                raise ValueError("rebuild the guide with the selected structured search rules")
    return package


def check_guide(directory: Path, source: Path, *, approval: str | None = None) -> CheckedPackage:
    return _verify(directory, load_guide(source), approval)


def pin_guide(directory: Path, source: Path, destination: Path, *, approval: str) -> None:
    """Freeze the expected scope and a real search probe separately from the registry."""
    if not approval:
        raise ValueError("missing package approval")
    guide = load_guide(source)
    package = _verify(directory, guide, approval)
    report = package.report
    if any(destination.resolve().is_relative_to(p.resolve()) for p in (directory, source)):
        raise ValueError("keep verification inputs outside reviewed assets")
    first = guide.rows[0]
    pin = GuidePin(
        format="mod-guide-pin-v1", publication=package.publication, label=guide.manifest.label,
        total=len(guide.rows), query=first.zh, entity_id=f"er:{first.kind}:{guide.manifest.dataset}-{first.slug}",
        rag_build_id=report["rag_build_id"], detail_build_id=report["detail_build_id"],
        transfer_sha256=guide.digest, report_sha256=package.report_sha256,
    )
    write(destination, pin.model_dump(mode="json"))


def stage_guide(current: Path, destination: Path, *, directory: Path, source: Path, approval: str,
                runtime: Path, feedback: Path) -> None:
    if not approval:
        raise ValueError("missing package approval")
    registry = load_registry(current)
    base = Publication.model_validate(registry["base"])
    if base.identity.dataset != "eldenring":
        raise ValueError("invalid registry base")
    guide = load_guide(source)
    package = _verify(directory, guide, approval)
    stage_checked(registry, destination, package=package, label=guide.manifest.label, runtime=runtime, feedback=feedback)


def withdraw_guide(current: Path, destination: Path, dataset: str) -> None:
    withdraw_dataset(current, destination, guide_id(dataset))

"""Preflight one private screenshot batch. Never score, publish or parse its labels."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from elden_rag.domain.dataset import Digest, Release
from elden_rag.domain.p0 import StrictModel
from elden_rag.evaluation.atlas_release import CURRENT_ATLAS
from elden_rag.evaluation.wiki_samples import (
    Blocked, Source, artifact, check_permissions, pinned_manifest, review_sources, run_cli,
)
from elden_rag.ingest.mod_guide import Text
from elden_rag.ingest.review_input import parse_review


ROOT = Path(__file__).resolve().parents[1] / "artifacts/rag/wiki-visual-samples"


class PriorUse(StrictModel):
    reviewer: Text
    groups: tuple[Digest, ...]
    images: tuple[Digest, ...]
    annotations: tuple[Digest, ...]


class Sample(StrictModel):
    group: Digest
    extension: Literal["png", "jpg", "jpeg", "webp"]
    image_sha256: Digest
    annotation_sha256: Digest


class Batch(StrictModel):
    format: Literal["wiki-visual-samples-v1"]
    identity: Release
    prior_use: PriorUse
    sources: dict[Digest, Source]
    samples: tuple[Sample, ...]


def _check_image(path: Path, extension: str | None = None) -> None:
    # Same preliminary checks as matchesImageHeader in web/src/search/icon-dialog.ts.
    with path.open("rb") as stream:
        header = stream.read(12)
    valid = {
        "png": header.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpeg": header.startswith(b"\xff\xd8\xff"),
        "webp": header.startswith(b"RIFF") and header[8:12] == b"WEBP",
    }
    if extension is None:
        if len(header) < 12 or not any(valid.values()):
            raise Blocked("unsupported_origin")
        return
    supported = valid["jpeg" if extension == "jpg" else extension]
    if len(header) < 12 or not supported or path.stat().st_size > 2 * 1024 * 1024:
        raise Blocked("unsupported_image")


def preflight(batch: str, pin: str | None) -> dict[str, int]:
    root, raw = pinned_manifest(ROOT, batch, pin)
    manifest = parse_review(raw, Batch, "visual samples")
    if not manifest.samples:
        raise Blocked("no_samples")
    prior = manifest.prior_use
    proofs = review_sources(manifest.identity, prior.reviewer, manifest.sources, kind="game_capture")
    groups = {sample.group for sample in manifest.samples}
    if groups != manifest.sources.keys():
        raise Blocked("source_mismatch")
    prior_images = set(prior.groups).union(prior.images)
    if groups.intersection(prior_images):
        raise Blocked("exposed_group")
    images = {sample.image_sha256 for sample in manifest.samples}
    labels = {sample.annotation_sha256 for sample in manifest.samples}
    if len(images) != len(manifest.samples) or len(labels) != len(manifest.samples):
        raise Blocked("duplicate_sample")
    if images.intersection(prior_images) or labels.intersection(prior.annotations):
        raise Blocked("exposed_sample")
    if any(sample.image_sha256 in groups and sample.image_sha256 != sample.group for sample in manifest.samples):
        raise Blocked("source_mismatch")
    all_images = prior_images | groups | images
    all_labels = labels.union(prior.annotations)
    if all_images.intersection(all_labels | proofs) or all_labels.intersection(proofs):
        raise Blocked("reused_artifact")

    check_permissions(root, proofs)
    for original in groups - images:
        _check_image(artifact(root, original, "origin", "origin"))
    for sample in manifest.samples:
        path = artifact(root, sample.image_sha256, sample.extension, "image")
        _check_image(path, sample.extension)
        artifact(root, sample.annotation_sha256, "labels", "annotation")
    return {"screenshots": len(images), "source_groups": len(groups)}


def main(argv: list[str] | None = None) -> int:
    return run_cli(preflight, __doc__, argv)


if __name__ == "__main__":
    raise SystemExit(main())

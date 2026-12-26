"""Read a version-bound, optional text-to-icon package."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import file_digest
import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from elden_rag.domain.dataset import Digest, Key
from elden_rag.domain.multimodal import IconBinding, VisualBuild
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.overlay import file_identity


class VisualManifest(StrictModel):
    schema_version: Literal[1]
    build: VisualBuild
    model: Literal["google/siglip2-base-patch16-224"]
    revision: Key
    preprocessing: Literal["black-premultiplied-bilinear-224-v1"]
    encoder_sha256: Digest
    tokenizer_sha256: Digest
    vectors_sha256: Digest
    entries_sha256: Digest
    threshold: float = Field(ge=-1, le=1)
    strong_threshold: float = Field(ge=-1, le=1)


class VisualEntry(StrictModel):
    asset_sha256: Digest
    entity_id: Key
    entity_type: Key
    variant: Key | None = None
    name: Key
    name_en: str | None = None
    aliases: tuple[Key, ...] = ()


class IconManifest(StrictModel):
    schema_version: Literal[2]
    build: VisualBuild
    model: Literal["google/siglip2-base-patch16-224"]
    revision: Key
    preprocessing: Literal["charcoal-34-bilinear-224-v1"]
    entries_sha256: Digest
    vectors_sha256: Digest
    # Schema 2 stores 32 x 32 premultiplied RGBA thumbnails in the same order as vectors.
    gallery_sha256: Digest
    threshold: float = Field(gt=0, le=1)


def _asset_path(root: Path, filename: str) -> Path:
    path = (root / filename).resolve(strict=True)
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("invalid visual asset path")
    return path


@dataclass(frozen=True, slots=True)
class VisualFile:
    path: Path
    identity: tuple[int, int, int, int]


class VisualFileVerifier:
    """Verify a shared file once per physical identity, always checking the caller's expected digest."""

    def __init__(self) -> None:
        self._seen: dict[Path, tuple[VisualFile, str]] = {}

    def require(self, root: Path, filename: str, expected: str) -> VisualFile:
        path = _asset_path(root, filename)
        asset = VisualFile(path, file_identity(path))
        cached = self._seen.get(path)
        if cached is None or cached[0] != asset:
            with path.open("rb") as stream:
                digest = file_digest(stream, "sha256").hexdigest()
            if file_identity(path) != asset.identity:
                raise ValueError("visual file changed during verification")
            self._seen[path] = asset, digest
        else:
            digest = cached[1]
        if digest != expected:
            raise ValueError("visual asset digest mismatch")
        return asset


def verified_file(root: Path, filename: str, expected: str) -> Path:
    return VisualFileVerifier().require(root, filename, expected).path


def _stamp(stat: os.stat_result) -> tuple[int, int, int, int, int]:
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


class MountedIconFiles:
    """Reuse verified image bytes only while mounting the base and its permitted mappings."""

    def __init__(self) -> None:
        self._seen: dict[str, tuple[tuple[int, int, int, int, int], str]] = {}

    def digest(self, path: Path, expected: str) -> str:
        key = str(path)
        cached = self._seen.get(key)
        if cached and cached[1] == expected and _stamp(path.stat()) == cached[0]:
            return cached[1]
        with path.open("rb") as stream:
            before = _stamp(os.fstat(stream.fileno()))
            value = file_digest(stream, "sha256").hexdigest()
            if _stamp(path.stat()) != before:
                raise ValueError("icon file changed during verification")
        if value == expected and before[1]:
            self._seen[key] = before, value
        return value

    def clear(self) -> None:
        self._seen.clear()


def _matrix(folder: Path, digest: str, size: int) -> Any:
    import numpy as np

    matrix = np.load(verified_file(folder, "vectors.npy", digest), allow_pickle=False, mmap_mode="r")
    if not isinstance(matrix, np.ndarray) or matrix.dtype != np.float16 or matrix.shape != (size, 768):
        raise ValueError("incompatible visual vectors")
    for start in range(0, size, 256):
        rows = matrix[start:start + 256].astype(np.float32)
        if not np.allclose(np.linalg.norm(rows, axis=1), 1, atol=0.002):
            raise ValueError("visual vectors must be normalized")
    return matrix


@dataclass(frozen=True)
class VisualStore:
    manifest: VisualManifest
    entries: tuple[VisualEntry, ...]
    keys: tuple[str, ...]
    vectors: Any

    def bindings(self) -> tuple[IconBinding, ...]:
        return tuple(
            IconBinding(build=self.manifest.build, asset_sha256=row.asset_sha256,
                        entity_id=row.entity_id, entity_type=row.entity_type, variant=row.variant)
            for row in self.entries
        )

    @classmethod
    def open(cls, root: Path, images: EntryImageStore, detail_build_id: str, *,
             icon_files: MountedIconFiles | None = None) -> VisualStore:
        current = VisualBuild(
            dataset_id=images.dataset_id, rag_build_id=images.rag_build_id,
            detail_build_id=detail_build_id, image_manifest_sha256=images.manifest_sha256,
            mapping_manifest_sha256=images.mapping_sha256,
        )
        folder = (root / current.dataset_id).resolve(strict=True)
        if not folder.is_relative_to(root.resolve()):
            raise ValueError("visual dataset escapes configured root")
        manifest = VisualManifest.model_validate_json((folder / "visual-manifest.json").read_bytes())
        if manifest.build != current or manifest.strong_threshold < manifest.threshold:
            raise ValueError("incompatible visual manifest")
        records = verified_file(folder, "entries.json", manifest.entries_sha256)
        entries = tuple(VisualEntry.model_validate(row) for row in json.loads(records.read_bytes()))
        keys = tuple(sorted({row.asset_sha256 for row in entries}))
        if not keys:
            raise ValueError("empty visual package")
        verified: dict[Path, str] = {}
        for row in entries:
            image = images.get(row.entity_id, build_id=detail_build_id)
            if image is not None and row.variant is not None:
                image = next((v for v in image.alternatives if v.label == row.variant), None)
            path = images.detail_path(image) if image else None
            if path is None:
                raise ValueError("unbound icon in visual package")
            if path not in verified:
                if icon_files is not None and (images.dataset_id == "eldenring" or row.entity_id in images.mapped_images):
                    verified[path] = icon_files.digest(path, row.asset_sha256)
                else:
                    with path.open("rb") as stream:
                        verified[path] = file_digest(stream, "sha256").hexdigest()
            if verified[path] != row.asset_sha256:
                raise ValueError("visual icon does not match active binding")
        return cls(manifest, entries, keys, _matrix(folder, manifest.vectors_sha256, len(keys)))

    def open_icons(self, root: Path) -> tuple[IconManifest, Any]:
        folder = (root / self.manifest.build.dataset_id).resolve(strict=True)
        if not folder.is_relative_to(root.resolve()):
            raise ValueError("icon dataset escapes configured root")
        manifest = IconManifest.model_validate_json((folder / "icon-manifest.json").read_bytes())
        if (manifest.build != self.manifest.build or manifest.revision != self.manifest.revision
                or manifest.entries_sha256 != self.manifest.entries_sha256):
            raise ValueError("incompatible icon manifest")
        return manifest, _matrix(folder, manifest.vectors_sha256, len(self.keys))

    def open_gallery(self, root: Path, manifest: IconManifest) -> Any:
        import numpy as np

        folder = (root / self.manifest.build.dataset_id).resolve(strict=True)
        if not folder.is_relative_to(root.resolve()):
            raise ValueError("gallery escapes configured root")
        file = VisualFileVerifier().require(folder, "gallery.npy", manifest.gallery_sha256)
        gallery = np.load(file.path, allow_pickle=False, mmap_mode="r")
        if file_identity(file.path) != file.identity:
            raise ValueError("icon gallery changed while opening")
        if not isinstance(gallery, np.ndarray) or gallery.dtype != np.uint8 or gallery.shape != (len(self.keys), 32, 32, 4):
            raise ValueError("incompatible icon gallery")
        return gallery

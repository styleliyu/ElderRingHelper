"""Read a version-bound, optional text-to-icon package."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import file_digest
import os
from pathlib import Path
from typing import Any, Literal
from zipfile import BadZipFile

from pydantic import Field

from elden_rag.domain.dataset import Digest, Key
from elden_rag.domain.multimodal import IconBinding, VisualBuild
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.entry_images import EntryImageStore, load_image_json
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

    def check_current(self) -> None:
        if file_identity(self.path) != self.identity:
            raise ValueError("visual file changed while opening")

    @classmethod
    def metadata(cls, folder: Path, name: str) -> tuple[VisualFile, Any]:
        path = _asset_path(folder, name)
        file = cls(path, file_identity(path))
        raw = path.read_bytes()
        file.check_current()
        return file, load_image_json(raw)

    def array(self) -> Any:
        import numpy as np

        try:
            array = np.load(self.path, allow_pickle=False, mmap_mode="r")
        except BadZipFile as exc:
            raise ValueError("invalid visual array") from exc
        if isinstance(array, np.lib.npyio.NpzFile):
            array.close()
            raise ValueError("expected a single visual array")
        self.check_current()
        return array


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


def _matrix(folder: Path, digest: str, size: int) -> tuple[VisualFile, Any]:
    import numpy as np

    file = VisualFileVerifier().require(folder, "vectors.npy", digest)
    matrix = file.array()
    if not isinstance(matrix, np.ndarray) or matrix.dtype != np.float16 or matrix.shape != (size, 768):
        raise ValueError("incompatible visual vectors")
    for start in range(0, size, 256):
        rows = matrix[start:start + 256].astype(np.float32)
        if not np.allclose(np.linalg.norm(rows, axis=1), 1, atol=0.002):
            raise ValueError("visual vectors must be normalized")
    file.check_current()
    return file, matrix


def _entries(folder: Path, digest: str) -> tuple[VisualFile, tuple[VisualEntry, ...]]:
    records = VisualFileVerifier().require(folder, "entries.json", digest)
    raw = records.path.read_bytes()
    records.check_current()
    rows = load_image_json(raw)
    if not isinstance(rows, list):
        raise ValueError("visual entries must be an array")
    entries = tuple(VisualEntry.model_validate(row) for row in rows)
    labels: dict[str, tuple[str, str, str | None]] = {}
    seen: set[tuple[str, str | None]] = set()
    for row in entries:
        binding = (row.entity_id, row.variant)
        label = (row.entity_type, row.name, row.name_en)
        if binding in seen or labels.setdefault(row.entity_id, label) != label:
            raise ValueError("ambiguous visual entry binding")
        seen.add(binding)
    return records, entries


@dataclass(frozen=True)
class VisualStore:
    manifest: VisualManifest
    entries: tuple[VisualEntry, ...]
    keys: tuple[str, ...]
    vectors: Any
    _bindings: tuple[VisualFile, ...] = ()
    _matrix_file: VisualFile | None = None

    def check_current(self, *, text: bool = False) -> None:
        for file in self._bindings:
            file.check_current()
        if text and self._matrix_file is not None:
            self._matrix_file.check_current()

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
        metadata, raw = VisualFile.metadata(folder, "visual-manifest.json")
        manifest = VisualManifest.model_validate(raw)
        if manifest.build != current or manifest.strong_threshold < manifest.threshold:
            raise ValueError("incompatible visual manifest")
        records, entries = _entries(folder, manifest.entries_sha256)
        keys = tuple(sorted({row.asset_sha256 for row in entries}))
        if not keys:
            raise ValueError("empty visual package")
        verified: dict[Path, str] = {}
        with images.detail_lookup() as detail_path:
            for row in entries:
                image = images.get(row.entity_id, build_id=detail_build_id)
                if image is not None and row.variant is not None:
                    image = next((v for v in image.alternatives if v.label == row.variant), None)
                if image is None:
                    raise ValueError("unbound icon in visual package")
                path = detail_path(image)
                if path is not None and path not in verified:
                    shared = images.dataset_id == "eldenring" or row.entity_id in images.mapped_images
                    if shared and icon_files is not None:
                        verified[path] = icon_files.digest(path, row.asset_sha256)
                    else:
                        with path.open("rb") as stream:
                            verified[path] = file_digest(stream, "sha256").hexdigest()
                if path is None or verified[path] != row.asset_sha256:
                    raise ValueError("visual icon does not match active binding")
        file, vectors = _matrix(folder, manifest.vectors_sha256, len(keys))
        store = cls(manifest, entries, keys, vectors, (metadata, records), file)
        images.check_current()
        store.check_current(text=True)
        return store

    def open_icons(self, root: Path) -> tuple[IconManifest, Any]:
        manifest, vectors, _, _ = self.open_verified_icons(root)
        return manifest, vectors

    def open_verified_icons(self, root: Path) -> tuple[IconManifest, Any, VisualFile, VisualFile]:
        folder = (root / self.manifest.build.dataset_id).resolve(strict=True)
        if not folder.is_relative_to(root.resolve()):
            raise ValueError("icon dataset escapes configured root")
        metadata, raw = VisualFile.metadata(folder, "icon-manifest.json")
        manifest = IconManifest.model_validate(raw)
        self._check_icon_manifest(manifest)
        file, vectors = _matrix(folder, manifest.vectors_sha256, len(self.keys))
        metadata.check_current()
        self.check_current()
        return manifest, vectors, metadata, file

    def _check_icon_manifest(self, manifest: IconManifest) -> None:
        if (manifest.build != self.manifest.build or manifest.revision != self.manifest.revision
                or manifest.entries_sha256 != self.manifest.entries_sha256):
            raise ValueError("incompatible icon manifest")

    def open_gallery(self, root: Path, manifest: IconManifest) -> Any:
        return self.open_verified_gallery(root, manifest)[1]

    def open_verified_gallery(self, root: Path, manifest: IconManifest) -> tuple[VisualFile, Any]:
        import numpy as np

        self._check_icon_manifest(manifest)
        folder = (root / self.manifest.build.dataset_id).resolve(strict=True)
        if not folder.is_relative_to(root.resolve()):
            raise ValueError("gallery escapes configured root")
        file = VisualFileVerifier().require(folder, "gallery.npy", manifest.gallery_sha256)
        gallery = file.array()
        if not isinstance(gallery, np.ndarray) or gallery.dtype != np.uint8 or gallery.shape != (len(self.keys), 32, 32, 4):
            raise ValueError("incompatible icon gallery")
        return file, gallery

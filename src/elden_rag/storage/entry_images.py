"""Read one explicit image release and/or a version-bound cross-dataset permission mapping.

Security & contract invariants:
- Local release assets still expose only manifest-listed WebP files inside `root / asset_version`.
- Cross-dataset icon reuse is never implicit: it requires an explicit versioned
  mapping manifest bound to (target_dataset, target_rag_build_id, target_detail_build_ids)
  and verified against the read-only source store's exact `asset_version` and
  `manifest_sha256`.
- Mapped entries reuse the source dataset's `/media/entry-images/...` URLs without
  duplicating WebP files, and never inherit unverified `alternatives`.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from stat import S_ISREG
from typing import Any

from elden_rag.domain.entry_images import EntryImage, EntryImageVariant
from elden_rag.storage.overlay import file_identity

_ALLOWED_VERIFICATION_BASES = frozenset({
    "same_entity_verified_icon_id_match",
    "skill_direct_ash",
    "skill_unique_weapon",
    "skill_shared_weapon_same_icon",
})


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate image package field")
    return fields


def load_image_json(raw: bytes) -> Any:
    """Read image bindings and their derived indexes with the same duplicate-key policy."""
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields)
    except RecursionError as exc:
        raise ValueError("invalid image package structure") from exc


def _build_ids(rag: str, details: Any) -> frozenset[str]:
    if not isinstance(details, list) or any(not isinstance(k, str) or not k.strip() for k in details):
        raise ValueError("invalid image detail build IDs")
    return frozenset([rag, *details])


def _file_stamp(info: os.stat_result) -> tuple[int, int, int]:
    # Windows directory enumeration supplies these without opening each WebP.
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns


class EntryImageStore:
    def __init__(
        self,
        root: Path | str | None = None,
        *,
        rag_build_id: str,
        api_prefix: str = "",
        dataset_id: str = "eldenring",
        mapping_manifest_path: Path | str | None = None,
        source_stores: Mapping[str, EntryImageStore] | None = None,
    ) -> None:
        if api_prefix and not re.fullmatch(r"/datasets/[a-z][a-z0-9-]{0,47}", api_prefix):
            raise ValueError("invalid image dataset prefix")
        self.root = Path(root).resolve() if root is not None else None
        self._api_prefix = api_prefix
        self.dataset_id = dataset_id
        self.rag_build_id = rag_build_id
        self.version: str | None = None
        self.manifest_sha256: str | None = None
        self.mapping_sha256: str | None = None
        self._mapping_source: EntryImageStore | None = None
        self.native_build_ids: frozenset[str] = frozenset()
        self.mapping_build_ids: frozenset[str] = frozenset()
        self.build_ids: frozenset[str] = frozenset()
        self.images: dict[str, EntryImage] = {}
        self.mapped_images: dict[str, EntryImage] = {}
        self.files: dict[str, Path] = {}
        self._file_stamps: dict[str, tuple[int, int, int]] = {}
        self._manifests: dict[Path, tuple[int, int, int, int]] = {}
        self.mapping_meta: dict[str, Any] | None = None

        has_native_manifest = self.root is not None and (self.root / "manifest.json").is_file()
        resolved_mapping_path: Path | None = None
        if mapping_manifest_path is not None:
            resolved_mapping_path = Path(mapping_manifest_path).resolve()
        elif self.root is not None and (self.root / "image-mapping.json").is_file() and source_stores:
            resolved_mapping_path = (self.root / "image-mapping.json").resolve()

        if not has_native_manifest and resolved_mapping_path is None:
            raise ValueError("no image manifest or permission mapping manifest found")

        if has_native_manifest:
            assert self.root is not None
            self._load_native_release(self.root, rag_build_id=rag_build_id, api_prefix=api_prefix)

        if resolved_mapping_path is not None:
            self._load_permission_mapping(
                resolved_mapping_path,
                rag_build_id=rag_build_id,
                dataset_id=dataset_id,
                source_stores=source_stores or {},
            )

        self.build_ids = self.native_build_ids | self.mapping_build_ids
        self.check_current()

    def _read_manifest(self, path: Path) -> bytes:
        self._manifests[path] = file_identity(path)
        return path.read_bytes()

    def check_current(self) -> None:
        """Check release and permission files once per operation, outside bulk entry loops."""
        for path, identity in self._manifests.items():
            if file_identity(path) != identity:
                raise ValueError("image release or permission mapping changed")

    def _load_native_release(self, root: Path, *, rag_build_id: str, api_prefix: str) -> None:
        manifest_path = root / "manifest.json"
        raw_bytes = self._read_manifest(manifest_path)
        manifest = load_image_json(raw_bytes)
        if (not isinstance(manifest, dict) or type(manifest.get("schema_version")) is not int
                or manifest["schema_version"] != 1 or manifest.get("rag_build_id") != rag_build_id):
            raise ValueError("image manifest is not paired with the active retrieval build")
        version = manifest.get("asset_version")
        if not isinstance(version, str) or not re.fullmatch(r"ei-[0-9a-f]{16}", version):
            raise ValueError("invalid image asset version")
        self.version = version
        self.manifest_sha256 = sha256(raw_bytes).hexdigest()
        self.native_build_ids = _build_ids(rag_build_id, manifest.get("detail_build_ids", []))

        # Multiple forms often use exactly the same immutable image metadata.
        # Include the whole value in the key so invalid/extra fields still
        # undergo validation rather than inheriting another entry's model.
        models: dict[str, EntryImage] = {}
        loaded_images: dict[str, EntryImage] = {}
        prefix = f"/media/entry-images/{version}/"
        if not isinstance(manifest.get("entries"), dict):
            raise ValueError("image entries must be an object")
        for key, value in manifest["entries"].items():
            signature = json.dumps(value, sort_keys=True, separators=(",", ":"))
            if signature not in models:
                image = EntryImage.model_validate(value)
                if len({v.label for v in image.alternatives}) != len(image.alternatives):
                    raise ValueError("duplicate image variant label")
                variants = (image, *image.alternatives)
                if any(not v.thumbnail.url.startswith(prefix + "thumb/")
                       or not v.detail.url.startswith(prefix + "detail/") for v in variants):
                    raise ValueError("resource version differs from manifest or image role is invalid")
                # Offline reviews must be able to examine the other bindings
                # even if this one pairs two different icon numbers.
                if any(v.thumbnail.url.rsplit("/", 1)[1] != v.detail.url.rsplit("/", 1)[1] for v in variants):
                    continue
                models[signature] = image
            loaded_images[key] = models[signature]

        asset_root = root / version
        directories: dict[str, tuple[Path, dict[str, os.DirEntry]]] = {}
        for image in models.values():
            for variant in (image, *image.alternatives):
                for resource in (variant.thumbnail, variant.detail):
                    relative = resource.url.removeprefix(prefix)
                    if relative in self.files:
                        continue
                    kind, filename = relative.split("/")
                    if kind not in directories:
                        directory = (asset_root / kind).resolve()
                        if not directory.is_relative_to(asset_root):
                            raise ValueError("listed image is missing or escapes the release")
                        try:
                            with os.scandir(directory) as entries:
                                directories[kind] = (directory, {entry.name: entry for entry in entries})
                        except OSError as exc:
                            raise ValueError("listed image is missing or escapes the release") from exc
                    directory, entries = directories[kind]
                    entry = entries.get(filename)
                    if entry is None or not entry.is_file():
                        raise ValueError("listed image is missing or escapes the release")
                    # Regular files use the directory listing's metadata.
                    # Only symlinks need a per-file target resolution.
                    path = (directory / filename).resolve() if entry.is_symlink() else directory / filename
                    if not path.is_relative_to(asset_root):
                        raise ValueError("listed image is missing or escapes the release")
                    self.files[relative] = path
                    self._file_stamps[relative] = _file_stamp(entry.stat())

        if api_prefix:
            def scoped(variant: EntryImage | EntryImageVariant) -> Any:
                return variant.model_copy(
                    update={
                        key: resource.model_copy(update={"url": api_prefix + resource.url})
                        for key in ("thumbnail", "detail")
                        for resource in (getattr(variant, key),)
                    }
                )

            scoped_models = {
                id(value): scoped(value).model_copy(
                    update={"alternatives": tuple(scoped(variant) for variant in value.alternatives)}
                )
                for value in models.values()
            }
            self.images = {key: scoped_models[id(value)] for key, value in loaded_images.items()}
        else:
            self.images = loaded_images

    def _load_permission_mapping(
        self,
        mapping_path: Path,
        *,
        rag_build_id: str,
        dataset_id: str,
        source_stores: Mapping[str, EntryImageStore],
    ) -> None:
        mapping_bytes = self._read_manifest(mapping_path)
        raw = load_image_json(mapping_bytes)
        if (not isinstance(raw, dict) or type(raw.get("schema_version")) is not int
                or raw["schema_version"] != 1):
            raise ValueError("unsupported image mapping schema_version")
        if raw.get("target_dataset") != dataset_id:
            raise ValueError("image mapping target_dataset does not match mounted dataset")
        if raw.get("target_rag_build_id") != rag_build_id:
            raise ValueError("image mapping target_rag_build_id does not match active retrieval build")
        source_dataset = raw.get("source_dataset")
        if not isinstance(source_dataset, str) or source_dataset not in source_stores:
            raise ValueError("image mapping source_dataset store is unavailable")
        src_store = source_stores[source_dataset]
        if src_store.dataset_id != source_dataset:
            raise ValueError("image mapping source_dataset differs from registered store")
        if not src_store.version or not src_store.manifest_sha256:
            raise ValueError("source image store has no verified release manifest")
        assert src_store.root is not None
        native = src_store.root / "manifest.json"
        self._manifests[native] = src_store._manifests[native]
        if raw.get("source_asset_version") != src_store.version:
            raise ValueError("image mapping source_asset_version mismatch")
        if raw.get("source_manifest_sha256") != src_store.manifest_sha256:
            raise ValueError("image mapping source_manifest_sha256 mismatch")

        entries = raw.get("entries")
        if not isinstance(entries, Mapping):
            raise ValueError("image mapping entries must be an object")

        native_ver = raw.get("native_asset_version")
        native_sha = raw.get("native_manifest_sha256")
        if native_ver is not None or native_sha is not None:
            if not self.version or not self.manifest_sha256:
                raise ValueError("image mapping references native store, but no native manifest is loaded")
            if native_ver != self.version:
                raise ValueError("image mapping native_asset_version mismatch")
            if native_sha != self.manifest_sha256:
                raise ValueError("image mapping native_manifest_sha256 mismatch")

        resolved: dict[str, EntryImage] = {}
        for target_eid, spec in entries.items():
            if not isinstance(target_eid, str) or not isinstance(spec, Mapping):
                raise ValueError("invalid image mapping entry")
            entry_source_ds = spec.get("source_dataset")
            basis = spec.get("verification_basis")
            icon_id = spec.get("icon_id")
            if basis not in _ALLOWED_VERIFICATION_BASES or type(icon_id) is not int or icon_id <= 0:
                raise ValueError(f"image mapping entry {target_eid} lacks verified icon identity")
            if basis != "same_entity_verified_icon_id_match":
                via_eid = spec.get("derived_via_entity_id")
                via_kind = spec.get("derived_via_kind")
                required_kind = "ash_of_war" if basis == "skill_direct_ash" else "weapon"
                if not isinstance(via_eid, str) or not via_eid.strip() or via_kind != required_kind:
                    raise ValueError(f"derived skill image mapping {target_eid} lacks provenance chain")

            if entry_source_ds == dataset_id:
                if not self.version or not self.manifest_sha256 or native_sha != self.manifest_sha256:
                    raise ValueError(f"native-derived image mapping {target_eid} lacks verified native manifest digest")
                chosen_store = self
            elif entry_source_ds == source_dataset:
                chosen_store = src_store
            else:
                raise ValueError(f"image mapping entry {target_eid} references unexpected source_dataset")

            src_eid = spec.get("source_entity_id")
            if not isinstance(src_eid, str) or src_eid not in chosen_store.images:
                raise ValueError(f"image mapping entry {target_eid} references unknown source entity {src_eid}")
            base_img = chosen_store.images[src_eid]
            variant_label = spec.get("source_variant")
            if variant_label is None:
                chosen_thumb = base_img.thumbnail
                chosen_detail = base_img.detail
            else:
                matched_variant = next((v for v in base_img.alternatives if v.label == variant_label), None)
                if matched_variant is None:
                    raise ValueError(
                        f"image mapping entry {target_eid} references unknown variant {variant_label}"
                    )
                chosen_thumb = matched_variant.thumbnail
                chosen_detail = matched_variant.detail

            for resource in (chosen_thumb, chosen_detail):
                code = Path(resource.url).stem
                if not code.isdecimal() or int(code) != icon_id:
                    raise ValueError(f"mapped resource differs from verified icon ID for {target_eid}")

            approved_alt_labels = spec.get("source_alternatives", [])
            if (not isinstance(approved_alt_labels, list)
                    or any(not isinstance(label, str) for label in approved_alt_labels)):
                raise ValueError("invalid mapped image alternatives")
            chosen_alts = tuple(v for v in base_img.alternatives if v.label in approved_alt_labels)
            if len(chosen_alts) != len(approved_alt_labels):
                raise ValueError("unknown or duplicate mapped image alternative")

            resolved[target_eid] = EntryImage(
                thumbnail=chosen_thumb,
                detail=chosen_detail,
                alternatives=chosen_alts,
            )

        self.mapped_images = resolved
        self._mapping_source = src_store
        self.mapping_sha256 = sha256(mapping_bytes).hexdigest()
        self.mapping_build_ids = _build_ids(rag_build_id, raw.get("target_detail_build_ids", []))
        self.mapping_meta = {
            "rules_version": raw.get("rules_version"),
            "target_release": raw.get("target_release"),
            "source_dataset": source_dataset,
            "source_asset_version": src_store.version,
            "source_manifest_sha256": src_store.manifest_sha256,
            "mapped_entries": len(resolved),
        }

    def get(self, entity_id: str, *, build_id: str) -> EntryImage | None:
        if build_id in self.native_build_ids:
            native = self.images.get(entity_id)
            if native is not None:
                return native
        if build_id in self.mapping_build_ids:
            mapped = self.mapped_images.get(entity_id)
            if mapped is not None:
                return mapped
        return None

    def detail_path(self, image: EntryImage | EntryImageVariant) -> Path | None:
        return self._detail_path(image, directories=None)

    def thumbnail_path(self, image: EntryImage | EntryImageVariant) -> Path | None:
        return self._resource_path(image.thumbnail.url, "thumb", directories=None)

    @contextmanager
    def detail_lookup(self) -> Iterator[Callable[[EntryImage | EntryImageVariant], Path | None]]:
        """Check each canonical parent before and after one bulk digest pass."""
        directories: set[Path] = set()
        yield partial(self._detail_path, directories=directories)
        for directory in directories:
            if directory.resolve(strict=True) != directory:
                raise ValueError("image directory changed during verification")

    def _detail_path(
        self, image: EntryImage | EntryImageVariant, *, directories: set[Path] | None,
    ) -> Path | None:
        return self._resource_path(image.detail.url, "detail", directories=directories)

    def _resource_path(self, url: str, expected: str, *, directories: set[Path] | None) -> Path | None:
        version, kind, filename = url.split("/")[-3:]
        if kind != expected:
            return None
        # Versions and numeric filenames are scoped to a dataset. The user's
        # media URL and the bytes checked when mounting must have the same owner.
        prefix = url.partition("/media/entry-images/")[0]
        owner = None
        for store in (self, self._mapping_source):
            if store is None or prefix != store._api_prefix:
                continue
            path = store._file(version, kind, filename, directories)
            if path is not None:
                if owner is not None and owner != path:
                    raise ValueError("ambiguous mapped image resource")
                owner = path
        return owner

    def file(self, version: str, kind: str, filename: str) -> Path | None:
        try:
            self.check_current()
        except (OSError, ValueError):
            return None
        return self._file(version, kind, filename, None)

    def _file(self, version: str, kind: str, filename: str, directories: set[Path] | None) -> Path | None:
        if not self.version or version != self.version:
            return None
        relative = f"{kind}/{filename}"
        path = self.files.get(relative)
        if path is None:
            return None
        try:
            info = path.stat(follow_symlinks=False)
            if (not S_ISREG(info.st_mode) or not info.st_size or getattr(info, "st_reparse_tag", 0)
                    or _file_stamp(info) != self._file_stamps[relative]):
                return None
            if directories is None:
                if path.resolve(strict=True) != path:
                    return None
            elif path.parent not in directories:
                if path.parent.resolve(strict=True) != path.parent:
                    return None
                directories.add(path.parent)
        except (OSError, RuntimeError):
            return None
        return path

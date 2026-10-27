"""Read one explicit image release; expose only manifest-listed WebP files."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

from elden_rag.domain.entry_images import EntryImage


class EntryImageStore:
    def __init__(self, root: Path | str, *, rag_build_id: str, api_prefix: str = "") -> None:
        if api_prefix and not re.fullmatch(r"/datasets/[a-z][a-z0-9-]{0,47}", api_prefix):
            raise ValueError("invalid image dataset prefix")
        self.root = Path(root).resolve()
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("schema_version") != 1 or manifest.get("rag_build_id") != rag_build_id:
            raise ValueError("image manifest is not paired with the active retrieval build")
        self.version = manifest["asset_version"]
        if not re.fullmatch(r"ei-[0-9a-f]{16}", self.version):
            raise ValueError("invalid image asset version")
        self.build_ids = frozenset([rag_build_id, *manifest.get("detail_build_ids", [])])
        # Multiple forms often use exactly the same immutable image metadata.
        # Include the whole value in the key so invalid/extra fields still
        # undergo validation rather than inheriting another entry's model.
        models: dict[str, EntryImage] = {}
        self.images: dict[str, EntryImage] = {}
        for key, value in manifest["entries"].items():
            signature = json.dumps(value, sort_keys=True, separators=(",", ":"))
            if signature not in models:
                models[signature] = EntryImage.model_validate(value)
            self.images[key] = models[signature]
        self.files: dict[str, Path] = {}
        prefix = f"/media/entry-images/{self.version}/"
        asset_root = self.root / self.version
        directories: dict[str, tuple[Path, dict[str, os.DirEntry]]] = {}
        for image in self.images.values():
            for variant in (image, *image.alternatives):
                for resource in (variant.thumbnail, variant.detail):
                    if not resource.url.startswith(prefix):
                        raise ValueError("resource version differs from manifest")
                    relative = resource.url.removeprefix(prefix)
                    if relative in self.files:
                        continue
                    kind, filename = relative.split('/')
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
        if api_prefix:
            def scoped(variant):
                return variant.model_copy(update={
                    key: resource.model_copy(update={"url": api_prefix + resource.url})
                    for key in ("thumbnail", "detail") for resource in (getattr(variant, key),)
                })
            scoped_models = {id(value): scoped(value).model_copy(update={
                "alternatives": tuple(scoped(variant) for variant in value.alternatives)
            }) for value in models.values()}
            self.images = {key: scoped_models[id(value)] for key, value in self.images.items()}

    def get(self, entity_id: str, *, build_id: str) -> EntryImage | None:
        return self.images.get(entity_id) if build_id in self.build_ids else None

    def file(self, version: str, kind: str, filename: str) -> Path | None:
        if version != self.version:
            return None
        return self.files.get(f"{kind}/{filename}")

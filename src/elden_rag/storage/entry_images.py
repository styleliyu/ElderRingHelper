"""Read one explicit image release; expose only manifest-listed WebP files."""
from __future__ import annotations

import json
from pathlib import Path
import re

from elden_rag.domain.entry_images import EntryImage


class EntryImageStore:
    def __init__(self, root: Path | str, *, rag_build_id: str) -> None:
        self.root = Path(root).resolve()
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("schema_version") != 1 or manifest.get("rag_build_id") != rag_build_id:
            raise ValueError("image manifest is not paired with the active retrieval build")
        self.version = manifest["asset_version"]
        if not re.fullmatch(r"ei-[0-9a-f]{16}", self.version):
            raise ValueError("invalid image asset version")
        self.build_ids = frozenset([rag_build_id, *manifest.get("detail_build_ids", [])])
        self.images = {key: EntryImage.model_validate(value) for key, value in manifest["entries"].items()}
        self.files: dict[str, Path] = {}
        prefix = f"/media/entry-images/{self.version}/"
        for image in self.images.values():
            for variant in (image, *image.alternatives):
                for resource in (variant.thumbnail, variant.detail):
                    if not resource.url.startswith(prefix):
                        raise ValueError("resource version differs from manifest")
                    relative = resource.url.removeprefix(prefix)
                    path = (self.root / self.version / relative).resolve()
                    if not path.is_relative_to(self.root / self.version) or not path.is_file():
                        raise ValueError("listed image is missing or escapes the release")
                    self.files[relative] = path

    def get(self, entity_id: str, *, build_id: str) -> EntryImage | None:
        return self.images.get(entity_id) if build_id in self.build_ids else None

    def file(self, version: str, kind: str, filename: str) -> Path | None:
        if version != self.version:
            return None
        return self.files.get(f"{kind}/{filename}")

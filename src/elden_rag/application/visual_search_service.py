"""Optional text-to-icon service. All three catalogues share the CPU text tower."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

from elden_rag.domain.multimodal import IconCatalog, IconHit
from elden_rag.retrieval.visual import IconNames, VisualEncoder, rank_icons
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_store import VisualEntry, VisualStore, verified_file


_LOAD_LOCK = Lock()


@lru_cache(maxsize=1)
def _shared_encoder(root: Path, encoder_sha256: str, tokenizer_sha256: str) -> VisualEncoder:
    model = verified_file(root, "int8.onnx", encoder_sha256)
    tokens = verified_file(root, "tokens.json", tokenizer_sha256)
    return VisualEncoder(model, tokens)


class VisualSearchService:
    def __init__(self, store: VisualStore, images: EntryImageStore, encoder_root: Path) -> None:
        self.store = store
        self.images = images
        self.encoder_root = encoder_root
        self.catalog = IconCatalog(store.manifest.build, store.bindings())
        self.entries = {row.entity_id: row for row in store.entries}
        self.names = IconNames(
            (row.asset_sha256, row.entity_id, row.name, row.aliases)
            for row in sorted(store.entries, key=lambda row: row.variant is not None)
        )

    def _entry(self, row: VisualEntry) -> dict[str, Any]:
        return {"id": row.entity_id, "type": row.entity_type, "name": row.name, "name_en": row.name_en}

    def search(self, query: str, allowed: frozenset[str], limit: int) -> list[dict[str, Any]]:
        eligible = {row.asset_sha256 for row in self.store.entries if row.entity_id in allowed}
        if not eligible:
            return []
        manifest = self.store.manifest
        with _LOAD_LOCK:
            encoder = _shared_encoder(self.encoder_root, manifest.encoder_sha256, manifest.tokenizer_sha256)
        values = encoder.scores(query, self.store.vectors)
        scores = {k: v for k, v in zip(self.store.keys, values, strict=True) if k in eligible}
        ranked = rank_icons(
            scores, self.names.search(query, allowed), threshold=manifest.threshold,
            strong_threshold=manifest.strong_threshold,
        )
        strengths = {key: strong for key, _, strong in ranked}
        hits = (
            IconHit(build=manifest.build, asset_sha256=key, matched_entity_id=entity)
            for key, entity, _ in ranked
        )
        cards = []
        for group in self.catalog.group_hits(hits, limit=limit, allowed_ids=allowed):
            first = group.entries[0]
            image = self.images.get(first.entity_id, build_id=manifest.build.detail_build_id)
            if image is None:
                continue
            thumbnail = image.thumbnail
            if first.variant is not None:
                thumbnail = next(v.thumbnail for v in image.alternatives if v.label == first.variant)
            cards.append({
                "thumbnail": thumbnail.url,
                "match": "strong" if strengths[group.asset_sha256] else "possible",
                "entries": [self._entry(self.entries[item.entity_id]) for item in group.entries],
            })
        return cards

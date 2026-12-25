"""Optional text-to-icon service. All three catalogues share the CPU text tower."""
from __future__ import annotations

from pathlib import Path
from threading import Lock
from typing import Any

from elden_rag.domain.multimodal import IconCatalog, IconHit
from elden_rag.retrieval.icon_match import IconMatcher
from elden_rag.retrieval.visual import IconNames, VisualEncoder, rank_icons
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_encoder import EncoderBinding, verify_encoder
from elden_rag.storage.visual_store import VisualEntry, VisualFileVerifier, VisualManifest, VisualStore


class VisualEncoderPool:
    """One lazy ONNX session shared by the catalogues of a single running application."""

    def __init__(self, *, layout_sha256: str | None = None) -> None:
        self.layout_sha256 = layout_sha256
        self._lock = Lock()
        self._files = VisualFileVerifier()
        self._binding: EncoderBinding | None = None
        self._encoder: VisualEncoder | None = None

    def _require(self, root: Path, manifest: VisualManifest) -> EncoderBinding:
        return verify_encoder(root, manifest, self._files, self.layout_sha256)

    def verify(self, root: Path, manifest: VisualManifest) -> None:
        with self._lock:
            self._require(root, manifest)

    def get(self, root: Path, manifest: VisualManifest) -> VisualEncoder:
        with self._lock:
            binding = self._require(root, manifest)
            if self._encoder is None or binding != self._binding:
                encoder = VisualEncoder(binding.model.path, binding.tokens.path)
                if self._require(root, manifest) != binding:
                    raise ValueError("visual encoder changed during loading")
                self._encoder = encoder
                self._binding = binding
            return self._encoder

    def clear(self) -> None:
        with self._lock:
            self._encoder = self._binding = None
            self._files = VisualFileVerifier()


class VisualSearchService:
    def __init__(self, store: VisualStore, images: EntryImageStore, encoder_root: Path | None,
                 *, encoders: VisualEncoderPool | None = None) -> None:
        self.store = store
        self.images = images
        self.encoder_root = encoder_root
        self.encoders = encoders or VisualEncoderPool()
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
        if self.encoder_root is None:
            raise ValueError("visual encoder is unavailable")
        encoder = self.encoders.get(self.encoder_root, manifest)
        values = encoder.scores(query, self.store.vectors)
        scores = {k: v for k, v in zip(self.store.keys, values, strict=True) if k in eligible}
        ranked = rank_icons(
            scores, self.names.search(query, allowed), threshold=manifest.threshold,
            strong_threshold=manifest.strong_threshold,
        )
        return self.cards(ranked, allowed, limit)

    def cards(
        self, ranked: list[tuple[str, str | None, bool]], allowed: frozenset[str], limit: int,
    ) -> list[dict[str, Any]]:
        manifest = self.store.manifest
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


_MATCH_LOCK = Lock()


class IconSearchService:
    def __init__(self, visual: VisualSearchService, root: Path) -> None:
        self.visual = visual
        self.manifest, self.vectors = visual.store.open_icons(root)
        self.matcher: IconMatcher | None = None
        self._primary = {
            r.entity_id: r.asset_sha256 for r in visual.store.entries if r.variant is None
        }

    def enable_upload(self, root: Path) -> None:
        self.matcher = IconMatcher(self.visual.store.open_gallery(root, self.manifest))

    def search(
        self, *, entity_id: str | None, pixels: bytes | None, allowed: frozenset[str], limit: int,
    ) -> list[dict[str, Any]]:
        keys = self.visual.store.keys
        eligible = {r.asset_sha256 for r in self.visual.store.entries if r.entity_id in allowed}
        if not eligible:
            return []
        if entity_id is not None:
            source = self._primary.get(entity_id)
            if source is None:
                return []
            eligible.difference_update(r.asset_sha256 for r in self.visual.store.entries if r.entity_id == entity_id)
            vector = self.vectors[keys.index(source)].astype("float32")
            values = (self.vectors @ vector).tolist()
            pairs = [(s, k) for k, s in zip(keys, values, strict=True) if k in eligible]
        elif pixels is not None and self.matcher is not None:
            indices = [i for i, key in enumerate(keys) if key in eligible]
            # Bound temporary window buffers across all datasets.
            with _MATCH_LOCK:
                scores = self.matcher.match(pixels, indices, threshold=self.manifest.threshold)
            pairs = [(s, keys[i]) for i, s in scores.items()]
        else:
            raise ValueError("missing icon query")
        ranked = [(key, None, pixels is not None) for score, key in sorted(pairs, reverse=True)[:limit]]
        return self.visual.cards(ranked, allowed, limit)

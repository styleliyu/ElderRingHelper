"""Optional text-to-icon service. All three catalogues share the CPU text tower."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Any

from elden_rag.domain.multimodal import IconCatalog, IconHit
from elden_rag.retrieval.icon_match import IconMatcher
from elden_rag.retrieval.visual import IconNames, VisualEncoder, rank_icons
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_encoder import EncoderBinding, verify_encoder
from elden_rag.storage.visual_store import IconManifest, VisualEntry, VisualFileVerifier, VisualManifest, VisualStore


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
        self._names: IconNames | None = None
        self._names_lock = Lock()

    @property
    def names(self) -> IconNames:
        """The alias and substring index is used only for text-to-icon queries."""
        with self._names_lock:
            if self._names is None:
                self._names = IconNames(
                    (row.asset_sha256, row.entity_id, row.name, row.aliases)
                    for row in sorted(self.store.entries, key=lambda row: row.variant is not None)
                )
            return self._names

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


class InvalidIconReference(ValueError):
    """A source selection is stale, inaccessible, or incompatible with this target."""


class _UploadMatcher:
    """Validate the gallery at mount, then build its derived arrays on the first pixel query."""

    def __init__(self, store: VisualStore, root: Path, manifest: IconManifest) -> None:
        self._root = root.resolve(strict=True)
        self._store = store
        self._manifest = manifest
        store.open_gallery(self._root, manifest)
        self._index: IconMatcher | None = None

    def match(self, pixels: bytes, indices: list[int], *, threshold: float) -> dict[int, float]:
        # The caller holds _MATCH_LOCK. Recheck the digest and shape before publishing the index.
        if self._index is None:
            gallery = self._store.open_gallery(self._root, self._manifest)
            self._index = IconMatcher(gallery)
        return self._index.match(pixels, indices, threshold=threshold)


class IconSearchService:
    def __init__(self, visual: VisualSearchService, root: Path) -> None:
        self.visual = visual
        self.manifest, self.vectors = visual.store.open_icons(root)
        self.matcher: _UploadMatcher | None = None
        self.reference_visible: Callable[[str], bool] | None = None
        self._primary = {
            r.entity_id: r.asset_sha256 for r in visual.store.entries if r.variant is None
        }
        self._variants: dict[str, dict[str, str]] = {}
        for row in visual.store.entries:
            if row.variant is not None:
                self._variants.setdefault(row.entity_id, {})[row.variant] = row.asset_sha256

    def enable_upload(self, root: Path) -> None:
        self.matcher = _UploadMatcher(self.visual.store, root, self.manifest)

    def compatible_with(self, source: IconSearchService) -> bool:
        """Only the M2 image towers need to agree. Their gallery files may differ."""
        left, right = self.manifest, source.manifest
        return (
            left.schema_version == right.schema_version and left.model == right.model
            and left.revision == right.revision and left.preprocessing == right.preprocessing
            and self.vectors.shape[1] == source.vectors.shape[1]
        )

    def _reference_asset(self, entity_id: str, detail_url: str) -> str:
        # Compare against the same variant selection used when opening the index.
        # Never parse, fetch, or resolve a user-supplied path.
        image = self.visual.images.get(entity_id, build_id=self.manifest.build.detail_build_id)
        if image is not None:
            if image.detail.url == detail_url and entity_id in self._primary:
                return self._primary[entity_id]
            for label, key in self._variants.get(entity_id, {}).items():
                variant = next((v for v in image.alternatives if v.label == label), None)
                if variant is not None and variant.detail.url == detail_url:
                    return key
        raise InvalidIconReference

    def search_reference(
        self, *, source: IconSearchService, dataset_id: str, build_id: str, entity_id: str, detail_url: str,
        allowed: frozenset[str], limit: int, require_similarity: bool = False,
    ) -> list[dict[str, Any]]:
        build = source.manifest.build
        if (dataset_id != build.dataset_id or build_id != build.detail_build_id
                or (source.reference_visible is not None and not source.reference_visible(entity_id))
                or not self.compatible_with(source)):
            raise InvalidIconReference
        key = source._reference_asset(entity_id, detail_url)
        cards = self._neighbours(source, entity_id, key, allowed, limit, require_similarity)
        # One asset can represent both a weapon and a skill on that weapon.
        # Keep the image order and put the matching entry type on the card.
        kind = source.visual.entries[entity_id].entity_type
        for card in cards:
            card["entries"].sort(key=lambda entry: entry["type"] != kind)
        return cards

    def _neighbours(
        self, source: IconSearchService, entity_id: str, asset: str, allowed: frozenset[str], limit: int,
        require_similarity: bool,
    ) -> list[dict[str, Any]]:
        eligible = {r.asset_sha256 for r in self.visual.store.entries if r.entity_id in allowed}
        local = source.manifest.build.dataset_id == self.manifest.build.dataset_id
        if local:
            if primary := source._primary.get(entity_id):
                eligible.discard(primary)
            eligible.difference_update(source._variants.get(entity_id, {}).values())
        if not eligible:
            return []
        # Both read-only M2 matrices were checked for unit-length rows at mount.
        vector = source.vectors[source.visual.store.keys.index(asset)].astype("float32")
        if local:
            values = (self.vectors @ vector).tolist()
        else:
            # A request may fan out to every library. Contract rows directly to
            # avoid a temporary float32 copy of each entire float16 matrix.
            import numpy as np

            values = np.einsum("nd,d->n", self.vectors, vector).tolist()
        pairs = [
            (key == asset, score, key)
            for key, score in zip(self.visual.store.keys, values, strict=True)
            if key in eligible and (not require_similarity or key == asset or score > 0)
        ]
        ranked = [(key, None, same) for same, _, key in sorted(pairs, reverse=True)[:limit]]
        return self.visual.cards(ranked, allowed, limit)

    def search(
        self, *, entity_id: str | None, pixels: bytes | None, allowed: frozenset[str], limit: int,
        require_similarity: bool = False,
    ) -> list[dict[str, Any]]:
        if entity_id is not None:
            source = self._primary.get(entity_id)
            if source is None:
                return []
            return self._neighbours(self, entity_id, source, allowed, limit, require_similarity)
        if pixels is None or self.matcher is None:
            raise ValueError("missing icon query")
        keys = self.visual.store.keys
        eligible = {r.asset_sha256 for r in self.visual.store.entries if r.entity_id in allowed}
        if not eligible:
            return []
        indices = [i for i, key in enumerate(keys) if key in eligible]
        # Bound temporary window buffers across all datasets.
        with _MATCH_LOCK:
            scores = self.matcher.match(pixels, indices, threshold=self.manifest.threshold)
        pairs = [(score, keys[i]) for i, score in scores.items()
                 if score >= self.manifest.threshold and keys[i] in eligible]
        ranked = [(key, None, True) for _, key in sorted(pairs, reverse=True)[:limit]]
        return self.visual.cards(ranked, allowed, limit)

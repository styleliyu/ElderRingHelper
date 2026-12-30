"""Optional text-to-icon service. All three catalogues share the CPU text tower."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from sys import exception
from threading import Lock
from traceback import clear_frames
from typing import Any

from elden_rag.application.catalog import CatalogService
from elden_rag.application.icon_text_search import visible_icon_members, visible_icon_source
from elden_rag.domain.multimodal import IconCatalog, IconHit
from elden_rag.retrieval.icon_match import IconMatcher
from elden_rag.retrieval.visual import IconNames, VisualEncoder, VisualWorkLock, matrix_scores, rank_icons
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_encoder import EncoderBinding, verify_encoder
from elden_rag.storage.visual_store import IconManifest, VisualEntry, VisualFileVerifier, VisualManifest, VisualStore


@contextmanager
def _release_failed_work() -> Iterator[None]:
    """Keep exception type and stack locations without pinning maps in completed worker frames."""
    previous = exception()
    try:
        yield
    except BaseException as error:
        # Numerical libraries may wrap a lower-level error holding their array arguments.
        # Leave an unrelated exception being handled by the caller untouched.
        pending = [error]
        seen = {id(previous)}
        while pending:
            failure = pending.pop()
            if id(failure) in seen:
                continue
            seen.add(id(failure))
            if failure.__traceback__ is not None:
                clear_frames(failure.__traceback__)
            pending.extend(e for e in (failure.__cause__, failure.__context__) if e is not None)
            if isinstance(failure, BaseExceptionGroup):
                pending.extend(failure.exceptions)
        raise


class VisualEncoderPool:
    """One lazy ONNX session shared by the catalogues of a single running application."""

    def __init__(self, *, layout_sha256: str | None = None) -> None:
        self.layout_sha256 = layout_sha256
        self._lock = Lock()
        self._files = VisualFileVerifier()
        self._binding: EncoderBinding | None = None
        self._encoder: VisualEncoder | None = None

    def _require(self, root: Path, manifest: VisualManifest) -> EncoderBinding:
        try:
            return verify_encoder(root, manifest, self._files, self.layout_sha256)
        except (OSError, ValueError):
            # A bad request for a different catalogue must not evict a healthy tower.
            if self._binding is not None:
                try:
                    self._binding.check_current()
                except (OSError, ValueError):
                    self._encoder = self._binding = None
            raise

    def check_binding(self, binding: EncoderBinding) -> None:
        try:
            binding.check_current()
        except (OSError, ValueError):
            with self._lock:
                if self._binding == binding:
                    self._encoder = self._binding = None
            raise

    def verify(self, root: Path, manifest: VisualManifest) -> None:
        with self._lock:
            self._require(root, manifest)

    def get(self, root: Path, manifest: VisualManifest, check_current: Callable[[], object] | None = None,
            on_bound: Callable[[EncoderBinding], None] | None = None) -> VisualEncoder:
        with self._lock:
            if check_current is not None:
                check_current()
            binding = self._require(root, manifest)
            if self._encoder is None or binding != self._binding:
                # Do not retain both sessions during a reload or keep a stale
                # session alive after a failed replacement.
                self._encoder = self._binding = None
                with _release_failed_work():
                    encoder = VisualEncoder(binding.model.path, binding.tokens.path)
                try:
                    if self._require(root, manifest) != binding:
                        raise ValueError("visual encoder changed during loading")
                    if check_current is not None:
                        check_current()
                    self._encoder = encoder
                    self._binding = binding
                finally:
                    # A failed or cancelled future can keep its traceback for
                    # much longer than the mount. Never pin a discarded session.
                    del encoder
            if on_bound is not None:
                on_bound(binding)
            return self._encoder

    def clear(self) -> None:
        with self._lock:
            self._encoder = self._binding = None
            self._files = VisualFileVerifier()


class _MountedVisual:
    """All heavy references shared by the text and icon endpoints of one mount."""

    def __init__(self, store: VisualStore, images: EntryImageStore, encoders: VisualEncoderPool | None) -> None:
        self.store = store
        self.images = images
        self.encoders = encoders if encoders is not None else VisualEncoderPool()
        self.catalog = IconCatalog(store.manifest.build, store.bindings())
        self.names: IconNames | None = None
        self.names_lock = Lock()


@dataclass(slots=True)
class _PendingCard:
    matched: str | None
    strong: bool
    # Even identical assets may have different URLs for different entries.
    members: list[tuple[dict[str, Any], str]]

    def result(self) -> dict[str, Any]:
        return {
            "thumbnail": self.members[0][1], "match": "strong" if self.strong else "possible",
            "entries": [entry for entry, _ in self.members],
        }


class VisualSearchService:
    def __init__(self, store: VisualStore, images: EntryImageStore, encoder_root: Path | None,
                 *, encoders: VisualEncoderPool | None = None) -> None:
        self._mounted: _MountedVisual | None = _MountedVisual(store, images, encoders)
        self.current_catalog: Callable[[VisualSearchService | IconSearchService | None], CatalogService] | None = None
        self.encoder_root = encoder_root
        self.entries = {row.entity_id: row for row in store.entries}
        self._bound_images = {
            eid: images.get(eid, build_id=store.manifest.build.detail_build_id) for eid in self.entries
        }

    @property
    def _active(self) -> _MountedVisual:
        mounted = self._mounted
        if mounted is None:
            raise ValueError("visual catalog has been released")
        return mounted

    @property
    def store(self) -> VisualStore:
        return self._active.store

    @property
    def images(self) -> EntryImageStore:
        return self._active.images

    @property
    def encoders(self) -> VisualEncoderPool:
        return self._active.encoders

    @property
    def catalog(self) -> IconCatalog:
        return self._active.catalog

    def close(self) -> None:
        # Other datasets may retain this service. Active readers keep their
        # own references to a map until they finish, without a forced unmap.
        self._mounted = None
        self.entries = {}
        self._bound_images = {}

    def check_current(self, requester: VisualSearchService | IconSearchService | None = None) -> CatalogService | None:
        self.store.check_current(text=requester is self)
        self.images.check_current()
        return self._registration(requester)

    def _registration(self, requester: VisualSearchService | IconSearchService | None = None) -> CatalogService | None:
        # Recheck ownership between work stages. File checks bracket the work and run again after waiting.
        build = self.store.manifest.build
        if (self.images.dataset_id != build.dataset_id or self.images.rag_build_id != build.rag_build_id
                or self.images.manifest_sha256 != build.image_manifest_sha256
                or self.images.mapping_sha256 != build.mapping_manifest_sha256):
            raise ValueError("visual catalog image binding changed")
        return self.current_catalog(requester) if self.current_catalog else None

    def _check_text(self) -> None:
        self.check_current(self)

    def _typed_member(self, eid: str, catalog: CatalogService | None) -> bool:
        types = getattr(catalog, "article_types", None)
        row = self.entries.get(eid)
        return row is not None and (types is None or row.entity_type in types.get(eid, ()))

    def visible(self, allowed: frozenset[str]) -> frozenset[str]:
        return self._visible(allowed, self.check_current())

    def _visible(self, allowed: frozenset[str], catalog: CatalogService | None) -> frozenset[str]:
        mounted = self._active
        build = mounted.store.manifest.build.detail_build_id
        ids = frozenset(
            eid for eid in allowed if (bound := self._bound_images.get(eid)) is not None
            and mounted.images.get(eid, build_id=build) is bound and self._typed_member(eid, catalog)
        )
        return visible_icon_members(catalog, ids) if catalog is not None else ids

    @property
    def names(self) -> IconNames:
        """The alias and substring index is used only for text-to-icon queries."""
        with self._active.names_lock:
            self._registration(self)
            names = self._active.names
            if names is None:
                names = IconNames(
                    (row.asset_sha256, row.entity_id, row.name, row.aliases)
                    for row in sorted(self.store.entries, key=lambda row: row.variant is not None)
                )
                self._check_text()
                self._active.names = names
            return names

    def _entry(self, row: VisualEntry, catalog: CatalogService | None) -> dict[str, Any]:
        eid = row.entity_id
        return {
            "id": eid, "type": row.entity_type,
            "name": catalog.article_names[eid] if catalog is not None else row.name,
            "name_en": getattr(catalog, "article_names_en", {}).get(eid) if catalog is not None else row.name_en,
        }

    def search(self, query: str, allowed: frozenset[str], limit: int) -> list[dict[str, Any]]:
        allowed = self._visible(allowed, self.check_current(self))
        if not allowed:
            return []
        manifest = self.store.manifest
        if self.encoder_root is None:
            raise ValueError("visual encoder is unavailable")
        # Capture only the verified file identities while the session is selected
        # under the pool lock. Other libraries can replace its cache during scoring.
        binding: EncoderBinding | None = None

        def remember(value: EncoderBinding) -> None:
            nonlocal binding
            binding = value

        def check_current() -> None:
            self._check_text()
            if binding is not None:
                self.encoders.check_binding(binding)

        encoder = self.encoders.get(self.encoder_root, manifest, self._check_text, remember)
        try:
            self._registration(self)
            with _release_failed_work():
                values = encoder.scores(query, self.store.vectors, check_current)
        finally:
            del encoder
        if not all(map(isfinite, values)):
            raise ValueError("invalid visual score")
        allowed = self._visible(allowed, self.check_current(self))
        eligible = {row.asset_sha256 for row in self.store.entries if row.entity_id in allowed}
        scores = {k: v for k, v in zip(self.store.keys, values, strict=True) if k in eligible}
        ranked = rank_icons(
            scores, self.names.search(query, allowed), threshold=manifest.threshold,
            strong_threshold=manifest.strong_threshold,
        )
        cards = self.cards(ranked, allowed, limit)
        check_current()
        return cards

    def _confirm_cards(self, pending: dict[str, _PendingCard], catalog: CatalogService | None) -> None:
        """Recheck the whole page after image I/O, without scanning the catalogue once per icon."""
        if not pending:
            return
        if self._registration() is not catalog:
            raise ValueError("visual catalog changed during selection")
        ids = frozenset(entry["id"] for card in pending.values() for entry, _ in card.members)
        visible = self._visible(ids, catalog)
        for key, card in list(pending.items()):
            card.members = [
                (entry, url) for entry, url in card.members
                if entry["id"] in visible and entry == self._entry(self.entries[entry["id"]], catalog)
            ]
            if not card.members or (card.matched is not None and card.members[0][0]["id"] != card.matched):
                del pending[key]

    def cards(
        self, ranked: Iterable[tuple[str, str | None, bool]], allowed: frozenset[str], limit: int,
    ) -> list[dict[str, Any]]:
        if limit < 1:
            raise ValueError("limit must be positive")
        manifest = self.store.manifest
        catalog = self.check_current()
        # Validate only the assets about to be served. A missing thumbnail or
        # detail must neither spend a result slot nor promote a hidden sibling.
        checked: dict[tuple[str, str], bool] = {}
        pending: dict[str, _PendingCard] = {}
        for key, entity, strong in ranked:
            if key in pending:
                continue
            hit = IconHit(build=manifest.build, asset_sha256=key, matched_entity_id=entity)
            groups = self.catalog.group_hits((hit,), limit=1, allowed_ids=allowed)
            if not groups:
                continue
            members = []
            for item in groups[0].entries:
                image = self.images.get(item.entity_id, build_id=manifest.build.detail_build_id)
                if (image is None or image is not self._bound_images.get(item.entity_id)
                        or (catalog is not None and item.entity_id not in catalog.article_names)
                        or not self._typed_member(item.entity_id, catalog)):
                    continue
                entry = self._entry(self.entries[item.entity_id], catalog)
                selected = image if item.variant is None else next(
                    (v for v in image.alternatives if v.label == item.variant), None,
                )
                if selected is None:
                    continue
                urls = (selected.detail.url, selected.thumbnail.url)
                if urls not in checked:
                    checked[urls] = (self.images.detail_path(selected) is not None
                                     and self.images.thumbnail_path(selected) is not None)
                if not checked[urls]:
                    continue
                members.append((entry, selected.thumbnail.url))
            if not members or (entity is not None and members[0][0]["id"] != entity):
                continue
            pending[key] = _PendingCard(entity, strong, members)
            if len(pending) == limit:
                self._confirm_cards(pending, catalog)
                if len(pending) == limit:
                    break
                # A withdrawal may cover the rest of the library. Narrow the
                # remaining ranks before probing more files to refill this page.
                allowed = self._visible(allowed, catalog)
                if not allowed:
                    return []
        else:
            self._confirm_cards(pending, catalog)
        return [card.result() for card in pending.values()]


_MATCH_LOCK = VisualWorkLock()
_UPLOAD_CHANGE = Lock()


class InvalidIconReference(ValueError):
    """A source selection is stale, inaccessible, or incompatible with this target."""


class _UploadMatcher:
    """Validate the gallery at mount, then build its derived arrays on the first pixel query."""

    def __init__(self, store: VisualStore, root: Path, manifest: IconManifest) -> None:
        self._root = root.resolve(strict=True)
        self._store = store
        self._manifest = manifest
        self._file, _ = store.open_verified_gallery(self._root, manifest)
        self._index: IconMatcher | None = None

    def match(self, pixels: bytes, indices: list[int], *, threshold: float) -> dict[int, float]:
        if len(pixels) != 224 * 224 * 3:
            raise ValueError("incorrect icon pixel count")
        uniform = pixels.count(pixels[:3]) == 224 * 224
        # The caller holds _MATCH_LOCK. A replaced gallery must pass full
        # verification again, even when an older index is already warm.
        try:
            self._file.check_current()
        except (OSError, ValueError):
            self._index = None
        else:
            if uniform:
                return {}
        if self._index is None:
            file, gallery = self._store.open_verified_gallery(self._root, self._manifest)
            if uniform:
                self._file = file
                return {}
            index = IconMatcher(gallery)
            file.check_current()
            self._file, self._index = file, index
        result = self._index.match(pixels, indices, threshold=threshold)
        self._file.check_current()
        return result


class IconSearchService:
    def __init__(self, visual: VisualSearchService, root: Path) -> None:
        self.visual = visual
        self.manifest, self.vectors, self._metadata, self._matrix_file = visual.store.open_verified_icons(root)
        self.matcher: _UploadMatcher | None = None
        self._upload_attempt: object | None = None
        self.reference_visible: Callable[[str], bool] | None = None
        self._primary = {
            r.entity_id: r.asset_sha256 for r in visual.store.entries if r.variant is None
        }
        self._variants: dict[str, dict[str, str]] = {}
        for row in visual.store.entries:
            if row.variant is not None:
                self._variants.setdefault(row.entity_id, {})[row.variant] = row.asset_sha256

    def enable_upload(self, root: Path) -> None:
        # Only serialize publication. Verification can read a large file and
        # must not block shutdown or the installation of a newer gallery.
        self._check_current()
        with _UPLOAD_CHANGE:
            self.matcher = None
            attempt = self._upload_attempt = object()
        matcher = _UploadMatcher(self.visual.store, root, self.manifest)
        try:
            self._check_current()
            with _UPLOAD_CHANGE:
                if self._upload_attempt is not attempt or self.vectors is None:
                    raise ValueError("icon upload binding changed")
                self.matcher = matcher
        finally:
            del matcher

    def close(self) -> None:
        """Drop only M2 resources. The application owns the shared visual catalogue."""
        with _UPLOAD_CHANGE:
            self._upload_attempt = None
            self.matcher = None
            self.vectors = None
            self._primary = {}
            self._variants = {}

    def _check_current(self, *, indexed: bool = False) -> CatalogService | None:
        if self.vectors is None:
            raise ValueError("icon catalogue has been released")
        self._metadata.check_current()
        if indexed:
            self._matrix_file.check_current()
        return self.visual.check_current(self)

    def compatible_with(self, source: IconSearchService) -> bool:
        """Only the M2 image towers need to agree. Their gallery files may differ."""
        left, right = self.manifest, source.manifest
        return (
            self.vectors is not None and source.vectors is not None
            and left.schema_version == right.schema_version and left.model == right.model
            and left.revision == right.revision and left.preprocessing == right.preprocessing
            and self.vectors.shape[1] == source.vectors.shape[1]
        )

    def _reference_asset(self, entity_id: str, detail_url: str) -> str:
        # Compare against the same variant selection used when opening the index.
        # Never parse, fetch, or resolve a user-supplied path.
        try:
            catalog = self._check_current(indexed=True)
            # A service may be remounted without reinstalling its HTTP routes.
            visible = (self.reference_visible(entity_id) if self.reference_visible is not None
                       else catalog is None or visible_icon_source(catalog, entity_id))
        except (OSError, ValueError) as exc:
            raise InvalidIconReference from exc
        if not visible or not self.visual._typed_member(entity_id, catalog):
            raise InvalidIconReference
        image = self.visual.images.get(entity_id, build_id=self.manifest.build.detail_build_id)
        if image is not None and image is self.visual._bound_images.get(entity_id):
            if (image.detail.url == detail_url and entity_id in self._primary
                    and self.visual.images.detail_path(image) is not None):
                return self._primary[entity_id]
            for label, key in self._variants.get(entity_id, {}).items():
                variant = next((v for v in image.alternatives if v.label == label), None)
                if (variant is not None and variant.detail.url == detail_url
                        and self.visual.images.detail_path(variant) is not None):
                    return key
        raise InvalidIconReference

    def search_reference(
        self, *, source: IconSearchService, dataset_id: str, build_id: str, entity_id: str, detail_url: str,
        allowed: frozenset[str], limit: int, require_similarity: bool = False,
    ) -> list[dict[str, Any]]:
        self._check_current(indexed=True)
        build = source.manifest.build
        if (dataset_id != build.dataset_id or build_id != build.detail_build_id
                or not self.compatible_with(source)):
            raise InvalidIconReference
        key = source._reference_asset(entity_id, detail_url)
        cards = self._neighbours(source, entity_id, key, allowed, limit, require_similarity)
        if (source.manifest.build != build or not self.compatible_with(source)
                or source._reference_asset(entity_id, detail_url) != key):
            raise InvalidIconReference
        # One asset can represent both a weapon and a skill on that weapon.
        # Keep the image order and put the matching entry type on the card.
        kind = source.visual.entries[entity_id].entity_type
        for card in cards:
            card["entries"].sort(key=lambda entry: entry["type"] != kind)
        self._check_current(indexed=True)
        return cards

    def _neighbours(
        self, source: IconSearchService, entity_id: str, asset: str, allowed: frozenset[str], limit: int,
        require_similarity: bool,
    ) -> list[dict[str, Any]]:
        allowed = self.visual._visible(allowed, self.visual._registration(self))
        eligible = {r.asset_sha256 for r in self.visual.store.entries if r.entity_id in allowed}
        local = source.manifest.build.dataset_id == self.manifest.build.dataset_id
        if local:
            if primary := source._primary.get(entity_id):
                eligible.discard(primary)
            eligible.difference_update(source._variants.get(entity_id, {}).values())
        if not eligible:
            return []
        # Both read-only M2 matrices were checked for unit-length rows at mount.
        source_vectors, vectors = source.vectors, self.vectors
        try:
            with _release_failed_work():
                if source_vectors is None or vectors is None:
                    raise ValueError("icon catalogue has been released")
                vector = source_vectors[source.visual.store.keys.index(asset)].astype("float32")
                if local:
                    values = matrix_scores(vectors, vector)
                else:
                    # Contract rows directly without copying each library's entire float16 matrix.
                    import numpy as np

                    values = np.einsum("nd,d->n", vectors, vector).tolist()
        finally:
            del source_vectors, vectors
        if not all(map(isfinite, values)):
            raise ValueError("invalid neighbour score")
        # A withdrawal while scoring must not leak a sibling or use up the
        # result limit. Keep the original source and variant exclusions.
        current = self.visual._visible(allowed, self.visual._registration(self))
        if current != allowed:
            eligible.intersection_update(
                row.asset_sha256 for row in self.visual.store.entries if row.entity_id in current
            )
        pairs = [
            (key == asset, score, key)
            for key, score in zip(self.visual.store.keys, values, strict=True)
            if key in eligible and (not require_similarity or key == asset or score > 0)
        ]
        ranked = ((key, None, same) for same, _, key in sorted(pairs, reverse=True))
        return self.visual.cards(ranked, current, limit)

    def _local_source(self, entity_id: str) -> str | None:
        key = self._primary.get(entity_id)
        catalog = self._check_current(indexed=True)
        if key is None or entity_id not in self.visual._visible(frozenset({entity_id}), catalog):
            return None
        image = self.visual._bound_images.get(entity_id)
        return key if image is not None and self.visual.images.detail_path(image) is not None else None

    def search(
        self, *, entity_id: str | None, pixels: bytes | None, allowed: frozenset[str], limit: int,
        require_similarity: bool = False,
    ) -> list[dict[str, Any]]:
        if entity_id is not None and pixels is not None:
            raise ValueError("provide exactly one icon source")
        if entity_id is not None:
            source = self._local_source(entity_id)
            if source is None:
                return []
            cards = self._neighbours(self, entity_id, source, allowed, limit, require_similarity)
            return cards if self._local_source(entity_id) == source else []
        self._check_current()
        if pixels is None or self.matcher is None:
            raise ValueError("missing icon query")
        if not allowed:
            return []
        attempt = self._upload_attempt
        # Bound temporary window buffers across all datasets.
        with _MATCH_LOCK:
            if self._upload_attempt is not attempt:
                raise ValueError("icon upload binding changed")
            allowed = self.visual._visible(allowed, self._check_current())
            keys = self.visual.store.keys
            eligible = {r.asset_sha256 for r in self.visual.store.entries if r.entity_id in allowed}
            if not eligible:
                return []
            indices = [i for i, key in enumerate(keys) if key in eligible]
            matcher = self.matcher
            if matcher is None:
                raise ValueError("icon upload was disabled")
            try:
                with _release_failed_work():
                    scores = matcher.match(pixels, indices, threshold=self.manifest.threshold)
                self._check_current()
                if self.matcher is not matcher:
                    raise ValueError("icon upload binding changed")
                # Keep the verified file stamp, not the mapped gallery, across card assembly.
                gallery = matcher._file if isinstance(matcher, _UploadMatcher) else None
            finally:
                del matcher
        if not scores:
            return []
        if any(type(i) is not int or not 0 <= i < len(keys) or not isfinite(score)
               for i, score in scores.items()):
            raise ValueError("invalid upload score")
        allowed = self.visual._visible(allowed, self.visual._registration(self))
        pairs = [(score, keys[i]) for i, score in scores.items()
                 if score >= self.manifest.threshold and keys[i] in eligible]
        # A revoked match must not consume a slot ahead of a visible group.
        ranked = [(key, None, True) for _, key in sorted(pairs, reverse=True)]
        cards = self.visual.cards(ranked, allowed, limit)
        self._check_current()
        if self._upload_attempt is not attempt or self.matcher is None:
            raise ValueError("icon upload binding changed")
        if gallery is not None:
            gallery.check_current()
        return cards

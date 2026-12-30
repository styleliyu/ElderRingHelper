"""Mount independent text, neighbour and upload capabilities on one verified icon catalog."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from weakref import ref

from fastapi import FastAPI

from elden_rag.application.catalog import CatalogService
from elden_rag.application.visual_search_service import IconSearchService, VisualEncoderPool, VisualSearchService
from elden_rag.storage.visual_store import MountedIconFiles, VisualStore
from .public_read import show_media


_UNAVAILABLE = (ImportError, OSError, ValueError, TypeError, AttributeError, EOFError)
_LOG = logging.getLogger(__name__)


def _disabled(component: str, dataset: str, error: Exception) -> None:
    # Validation errors can include private paths or input records. Use fixed
    # categories even for exceptions raised by optional third-party readers.
    kinds = (FileNotFoundError, PermissionError, *_UNAVAILABLE)
    reason = next(kind.__name__ for kind in kinds if isinstance(error, kind))
    _LOG.warning("%s disabled for %s (%s)", component, dataset, reason)


def _unregistered_owners(app: FastAPI) -> tuple[IconSearchService | VisualSearchService, ...]:
    """Support applications wired directly without install_visual_services."""
    icons = getattr(app.state, "icon_search", None)
    visual = getattr(app.state, "visual_search", None)
    owners: list[IconSearchService | VisualSearchService] = []
    if isinstance(icons, IconSearchService):
        owners.append(icons)
        embedded = getattr(icons, "visual", None)
        if isinstance(embedded, VisualSearchService):
            owners.append(embedded)
    if isinstance(visual, VisualSearchService) and all(visual is not owner for owner in owners):
        owners.append(visual)
    return tuple(owners)


def release_visual_services(app: FastAPI) -> None:
    """Detach the public registrations, then close only the resources acquired at mount."""
    state = app.state
    owners = getattr(state, "_visual_owners", None)
    if owners is None:
        owners = _unregistered_owners(app)
    # An empty snapshot also protects later borrowed registrations on repeated shutdown.
    state._visual_owners = ()
    state.indexed_icon_sources = {}
    state.icon_search = None
    state.visual_search = None
    errors: list[BaseException] = []
    for owner in owners:
        try:
            owner.close()
        except BaseException as exc:
            errors.append(exc)
    if errors:
        first, *secondary = errors
        if secondary:
            if first.__cause__ is not None:
                secondary.insert(0, first.__cause__)
            raise first from BaseExceptionGroup("Additional visual cleanup failures", secondary)
        raise first


def _bind_catalog(app: FastAPI, visual: VisualSearchService) -> None:
    mounted = ref(app)
    service = ref(visual)
    build = visual.store.manifest.build

    def current_catalog(requester: VisualSearchService | IconSearchService | None = None) -> CatalogService:
        owner, active = mounted(), service()
        if owner is None or active is None:
            raise ValueError("visual service has been released")
        state = owner.state
        # M1 and M2 share a catalogue but either endpoint can be withdrawn independently.
        if isinstance(requester, IconSearchService):
            if state.icon_search is not requester or requester.visual is not active:
                raise ValueError("icon search registration changed")
        elif requester is not None and state.visual_search is not requester:
            raise ValueError("visual search registration changed")
        catalog = state.catalog_service
        repo = getattr(catalog, "repository", None)
        # References can reach this service through another dataset, without
        # passing through the original mounted route's registration check.
        binding = getattr(state, "dataset_binding", None)
        if (state.dataset_id != build.dataset_id or state.entry_images is not active.images
                or catalog is None or catalog.build_id != build.detail_build_id
                or getattr(catalog, "_closed", False) or getattr(repo, "_closed", False)
                or getattr(repo, "build_id", catalog.build_id) != catalog.build_id
                or (binding is not None and not binding.catalog_available())
                or not show_media(build.dataset_id, public=getattr(repo, "public_only", False))):
            raise ValueError("visual service is no longer bound to this catalog")
        return catalog

    current_catalog()
    visual.current_catalog = current_catalog


def install_visual_services(app: FastAPI, encoders: VisualEncoderPool | None = None, *,
                            icon_files: MountedIconFiles | None = None) -> None:
    state = app.state
    if getattr(state, "_visual_owners", None) is not None:
        release_visual_services(app)
    state._visual_owners = ()
    state.visual_encoders = encoders if encoders is not None else VisualEncoderPool(
        layout_sha256=os.environ.get("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256"),
    )
    state.visual_search = None
    state.icon_search = None
    visual_root = os.environ.get("ELDEN_RAG_VISUAL_ROOT")
    encoder_root = os.environ.get("ELDEN_RAG_VISUAL_ENCODER_ROOT")
    icon_root = os.environ.get("ELDEN_RAG_ICON_ROOT")
    gallery_root = os.environ.get("ELDEN_RAG_ICON_GALLERY_ROOT")
    if (not visual_root or not (encoder_root or icon_root)
            or state.entry_images is None or state.catalog_service is None):
        return

    encoder = Path(encoder_root) if encoder_root else None
    try:
        store = VisualStore.open(Path(visual_root), state.entry_images, state.catalog_service.build_id,
                                 icon_files=icon_files)
        visual = VisualSearchService(store, state.entry_images, encoder, encoders=state.visual_encoders)
        _bind_catalog(app, visual)
    except _UNAVAILABLE as error:
        _disabled("Visual catalog", state.dataset_id, error)
        return
    if encoder is not None:
        try:
            state.visual_encoders.verify(encoder, store.manifest)
            state._visual_owners = (visual,)
            state.visual_search = visual
        except _UNAVAILABLE as error:
            _disabled("Visual text encoder", state.dataset_id, error)
    if icon_root:
        try:
            icons = IconSearchService(visual, Path(icon_root))
            # M2 uses the same M1 mapping even if the text tower was disabled.
            state._visual_owners = (icons, visual)
            state.icon_search = icons
        except _UNAVAILABLE as error:
            _disabled("Icon search", state.dataset_id, error)
    if gallery_root and state.icon_search is not None:
        try:
            state.icon_search.enable_upload(Path(gallery_root))
        except _UNAVAILABLE as error:
            _disabled("Image upload search", state.dataset_id, error)

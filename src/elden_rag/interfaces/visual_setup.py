"""Mount independent text, neighbour and upload capabilities on one verified icon catalog."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI

from elden_rag.application.visual_search_service import IconSearchService, VisualEncoderPool, VisualSearchService
from elden_rag.storage.visual_store import MountedIconFiles, VisualStore


_UNAVAILABLE = (ImportError, OSError, ValueError, TypeError, AttributeError, EOFError)
_LOG = logging.getLogger(__name__)


def release_visual_services(app: FastAPI) -> None:
    """Detach local and peer indexes so Windows can release private memory-mapped files."""
    app.state.indexed_icon_sources = {}
    app.state.icon_search = None
    app.state.visual_search = None


def install_visual_services(app: FastAPI, encoders: VisualEncoderPool | None = None, *,
                            icon_files: MountedIconFiles | None = None) -> None:
    state = app.state
    state.visual_encoders = encoders or VisualEncoderPool(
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
    except _UNAVAILABLE:
        _LOG.warning("Visual catalog disabled for %s", state.dataset_id)
        return
    if encoder is not None:
        try:
            state.visual_encoders.verify(encoder, store.manifest)
            state.visual_search = visual
        except _UNAVAILABLE:
            _LOG.warning("Visual text encoder disabled for %s", state.dataset_id)
    if icon_root:
        try:
            state.icon_search = IconSearchService(visual, Path(icon_root))
        except _UNAVAILABLE:
            _LOG.warning("Icon search disabled for %s", state.dataset_id)
    if gallery_root and state.icon_search is not None:
        try:
            state.icon_search.enable_upload(Path(gallery_root))
        except _UNAVAILABLE:
            _LOG.warning("Image upload search disabled for %s", state.dataset_id)

"""Private vanilla basemap. The source images and manifest are never mounted."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from elden_rag.interfaces.entry_access import _approved_game
from elden_rag.interfaces.public_read import public_read
from elden_rag.storage.map_routes import vanilla_routes_available
from elden_rag.storage.wiki_basemap import Basemap


_HEADERS = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
_UNAVAILABLE = (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, OverflowError)


def _open(request: Request, revision: str | None = None) -> tuple[Basemap, str]:
    state = request.app.state
    path = os.environ.get("ELDEN_RAG_WORLD_MAP")
    pin = os.environ.get("ELDEN_RAG_WORLD_MAP_SHA256")
    if (not path or not pin or (revision is not None and revision != pin) or request.query_params
            or public_read(request) or not _approved_game(request.app, request, dataset_id="eldenring")
            or not vanilla_routes_available(state.detail_projection_service.repository)):
        raise ValueError("unavailable map")
    return Basemap.read(Path(path), pin), state.detail_projection_service.repository.build_id


def install_wiki_basemap(app: FastAPI) -> None:
    @app.get("/v1/map/basemap", include_in_schema=False)
    def metadata(request: Request) -> Response:
        try:
            basemap, build = _open(request)
            return JSONResponse(basemap.metadata(build), headers=_HEADERS)
        except _UNAVAILABLE:
            return Response(status_code=404, headers=_HEADERS)

    @app.get("/v1/map/basemap/{revision}/{layer}/{level}/{x}/{y}.webp", include_in_schema=False)
    def tile(request: Request, revision: str, layer: str, level: str, x: str, y: str) -> Response:
        try:
            basemap, _ = _open(request, revision)
            return Response(basemap.tile(layer, level, x, y), media_type="image/webp", headers=_HEADERS)
        except _UNAVAILABLE:
            return Response(status_code=404, headers=_HEADERS)

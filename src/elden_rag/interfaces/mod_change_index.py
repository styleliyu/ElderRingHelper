"""Request-scoped access to the installed Mod's change index."""
from __future__ import annotations

import sqlite3
from threading import Lock

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.mod_change_index import (
    MOD_DATASETS, ORIGINAL_ID, ChangeKind, ModChangeIndex, ModChangePage,
)
from elden_rag.interfaces.entry_access import _approved_game
from elden_rag.interfaces.public_read import public_read
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.storage.overlay import file_identity


def _snapshot(request: Request) -> tuple:
    app = request.app
    state = app.state
    owner = state.dataset_id
    if (owner not in MOD_DATASETS or public_read(request) or not _approved_game(app, request, dataset_id=owner)
            or not state.detail_enabled or state.knowledge_facade is None):
        raise HTTPException(404, "当前资料库没有改动索引")
    catalog = state.catalog_service
    search = state.search_service.repository
    detail = state.detail_projection_service.repository
    if (state.detail_diagnostics.get("build_id") != detail.build_id or getattr(catalog, "_closed", False) or any(
        getattr(repo, "_closed", False) or repo.manifest.get("active_build_id") != repo.build_id
        or repo.verified_database_identity != file_identity(repo.database_path)
        for repo in (search, detail)
    )):
        raise HTTPException(503, "改动索引暂不可用")
    return (
        owner, catalog, search, detail, search.build_id, detail.build_id,
        search.verified_database_identity, detail.verified_database_identity,
        detail.manifest["options"]["detail_game_version"],
    )


class _ChangeReader:
    def __init__(self) -> None:
        self.lock = Lock()
        self.bound: tuple | None = None
        self.index: ModChangeIndex | None = None


def install_mod_change_index(app: FastAPI) -> None:
    get_reader = bind_reader(app, _ChangeReader())

    @app.get("/v1/mod-changes", response_model=ModChangePage)
    def mod_changes(
        request: Request, response: Response, kind: ChangeKind = "all",
        entity_type: str = Query(default="all", pattern=r"^[a-z][a-z_]{0,39}$"),
        original_id: str | None = Query(default=None, pattern=ORIGINAL_ID),
        q: str = Query(default="", max_length=64),
        offset: int = Query(default=0, ge=0, le=100_000), limit: int = Query(default=24, ge=1, le=40),
    ) -> ModChangePage:
        response.headers["Cache-Control"] = "private, no-store"
        params = request.query_params
        if (set(params) - {"entity_type", "original_id", "kind", "q", "offset", "limit"}
                or len(params.multi_items()) != len(params)
                or (q and not q.isprintable())):
            raise HTTPException(422, "无效的改动筛选条件")
        try:
            snapshot = _snapshot(request)
            reader = get_reader(request)
            with reader.lock:
                if reader.index is None or reader.bound != snapshot:
                    owner, catalog, *_ = snapshot
                    current = ModChangeIndex(catalog, owner)
                    if snapshot != _snapshot(request):
                        raise HTTPException(503, "改动索引暂不可用")
                    reader.bound, reader.index = snapshot, current
                current = reader.index
            if entity_type != "all" and entity_type not in current.entity_types:
                raise HTTPException(422, "当前资料库没有这一类改动")
            page = current.page(kind, q, offset, limit, entity_type, original_id)
            if snapshot != _snapshot(request):
                raise HTTPException(503, "改动索引暂不可用")
            return page
        except (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(503, "改动索引暂不可用") from exc

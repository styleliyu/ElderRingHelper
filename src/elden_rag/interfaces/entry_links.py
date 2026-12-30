"""Local skill navigation for pinned game releases. No public source grant is implied."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.entry_links import (
    EntryLinks, LinkDirection, LinkKind, UnknownLinkEntry, read_entry_links,
)
from elden_rag.interfaces.entry_access import GameReaders, check_entry_read
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage import RepositoryVersionError


def install_entry_links(app: FastAPI) -> None:
    @app.get("/v1/entries/{entity_id}/links", response_model=EntryLinks, responses={
        404: {"description": "Unknown entry"}, 409: {"description": "Stale link cursor"},
        422: {"description": "Invalid link query"}, 503: {"description": "Link index unavailable"},
    })
    def links(
        request: Request, response: Response, entity_id: str, kind: LinkKind, direction: LinkDirection,
        limit: int = Query(default=20, ge=1, le=100),
        cursor: str | None = Query(default=None, min_length=1, max_length=2048),
        weapon_type: int | None = Query(default=None, ge=0),
    ) -> EntryLinks:
        access = check_entry_read(request, response, entity_id)
        state = request.app.state
        readers = GameReaders.capture(request.app) if access["entry_links"] else None
        try:
            page = read_entry_links(
                state.catalog_service, state.detail_projection_service.repository,
                dataset_id=state.dataset_id, entity_id=entity_id,
                kind=kind, direction=direction, limit=limit, cursor=cursor, weapon_type=weapon_type,
                permitted=access["entry_links"],
            )
            if readers is not None and not readers.current(request.app, request):
                raise HTTPException(503, "词条关联暂不可用", headers={"Cache-Control": "private, no-store"})
            return page
        except UnknownLinkEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except CursorError:
            raise
        except (sqlite3.Error, RepositoryVersionError, ValueError, KeyError) as exc:
            raise HTTPException(503, "词条关联暂不可用") from exc

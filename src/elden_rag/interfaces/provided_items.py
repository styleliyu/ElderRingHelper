"""Private, edition-bound reverse navigation for explicit acquisition providers."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.provided_items import ProvidedItems, UnknownProvider, read_provided_items
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.provided_items import ProvidedMethod, ProviderEvidence


def install_provided_items(app: FastAPI) -> None:
    get_evidence = bind_reader(app, ProviderEvidence())

    @app.get("/v1/entries/{entity_id}/provided-items", response_model=ProvidedItems, responses={
        404: {"description": "Unknown provider"}, 409: {"description": "Stale provider cursor"},
        422: {"description": "Invalid provider query"}, 503: {"description": "Provided items unavailable"},
    })
    def provided_items(
        request: Request, response: Response, entity_id: str, method: ProvidedMethod | None = None,
        limit: int = Query(default=20, ge=1, le=50),
        cursor: str | None = Query(default=None, min_length=1, max_length=2048, pattern=r"^[A-Za-z0-9_-]+={0,2}$"),
    ) -> ProvidedItems:
        access = check_entry_read(request, response, entity_id)
        params = request.query_params
        if any(k not in {"method", "limit", "cursor"} or len(params.getlist(k)) != 1
               or not v.strip() or not v.isprintable() for k, v in params.items()):
            raise HTTPException(422, "无效的来源查询条件")
        state = request.app.state
        try:
            return read_provided_items(
                state.catalog_service, state.detail_projection_service.repository,
                getattr(state, "map_reader", None), get_evidence(request), dataset_id=state.dataset_id,
                entity_id=entity_id, permitted=access.get("provided_items") is True,
                method=method, limit=limit, cursor=cursor,
            )
        except UnknownProvider as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except CursorError:
            raise
        except (OSError, sqlite3.Error, RepositoryVersionError, ValueError, TypeError, KeyError) as exc:
            raise HTTPException(503, "物品来源暂不可用") from exc

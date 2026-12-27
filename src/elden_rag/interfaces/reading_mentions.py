"""Local article navigation by literal mentions, separate from factual edges."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.reading_mentions import (
    ReadingMentions, ReadingMentionsReader, UnknownMentionEntry,
)
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage import RepositoryVersionError


def install_reading_mentions(app: FastAPI) -> None:
    reader = ReadingMentionsReader()

    @app.get("/v1/entries/{entity_id}/mentions", response_model=ReadingMentions, responses={
        404: {"description": "Unknown entry"}, 409: {"description": "Stale mention cursor"},
        422: {"description": "Invalid mention query"}, 503: {"description": "Mention index unavailable"},
    })
    def mentions(
        request: Request, response: Response, entity_id: str,
        limit: int = Query(default=20, ge=1, le=100),
        cursor: str | None = Query(default=None, min_length=1, max_length=2048),
    ) -> ReadingMentions:
        access = check_entry_read(request, response, entity_id)
        state = request.app.state
        try:
            return reader.read(
                state.catalog_service, state.detail_projection_service.repository,
                dataset_id=state.dataset_id, entity_id=entity_id, limit=limit, cursor=cursor,
                permitted=access["entry_links"],
            )
        except UnknownMentionEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except CursorError:
            raise
        except (sqlite3.Error, RepositoryVersionError, KeyError, ValueError) as exc:
            raise HTTPException(503, "正文提及暂不可用") from exc

"""Local article navigation by literal mentions, separate from factual edges."""
from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.guide_mentions import GuideMentionsReader
from elden_rag.application.reading_mentions import (
    ReadingMentions, ReadingMentionsReader, UnknownMentionEntry,
)
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage import RepositoryVersionError


def install_reading_mentions(app: FastAPI) -> None:
    get_reader = bind_reader(app, ReadingMentionsReader())
    get_guide_reader = bind_reader(app, GuideMentionsReader())

    @app.get("/v1/entries/{entity_id}/mentions", response_model=ReadingMentions, responses={
        404: {"description": "Unknown entry"}, 409: {"description": "Stale mention cursor"},
        422: {"description": "Invalid mention query"}, 503: {"description": "Mention index unavailable"},
    })
    def mentions(
        request: Request, response: Response, entity_id: str,
        limit: int = Query(default=20, ge=1, le=100),
        cursor: str | None = Query(default=None, min_length=1, max_length=2048),
        lang: Literal["zh", "en"] = Query(default="zh"),
    ) -> ReadingMentions:
        access = check_entry_read(request, response, entity_id)
        state = request.app.state
        try:
            local = not public_read(request)
            if local and access.get("guide_mentions") is True:
                bound = state.guide_reading
                if state.detail_diagnostics.get("build_id", bound.detail_build) != bound.detail_build:
                    return ReadingMentions(dataset_id=state.dataset_id, entity_id=entity_id, build_id=bound.detail_build)
                return get_guide_reader(request).read(
                    bound.catalog, dataset_id=state.dataset_id, entity_id=entity_id,
                    items=bound.items, digest=bound.digest, language=lang, limit=limit, cursor=cursor,
                )
            permitted = local and access["entry_links"]
            chapter_reader = None
            if permitted:
                facade = getattr(state, "knowledge_facade", None)
                candidate = getattr(facade, "_entry_detail_service", None)
                if getattr(candidate, "search_service", None) is state.detail_projection_service:
                    chapter_reader = candidate
            return get_reader(request).read(
                state.catalog_service, state.detail_projection_service.repository,
                dataset_id=state.dataset_id, entity_id=entity_id, limit=limit, cursor=cursor,
                permitted=permitted, chapter_reader=chapter_reader,
            )
        except UnknownMentionEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except CursorError:
            raise
        except (sqlite3.Error, RepositoryVersionError, KeyError, ValueError) as exc:
            raise HTTPException(503, "正文提及暂不可用") from exc

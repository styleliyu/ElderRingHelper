"""Local, same-build reverse links from a location to its visible quest steps."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.facade import KnowledgeFacadeError
from elden_rag.application.quest_places import QuestPlaceIndex, QuestPlaces, UnknownPlaceEntry, read_quest_places
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.storage import RepositoryVersionError


def install_quest_places(app: FastAPI) -> None:
    get_index = bind_reader(app, QuestPlaceIndex())

    @app.get("/v1/entries/{entity_id}/quest-places", response_model=QuestPlaces, responses={
        404: {"description": "Unknown entry"}, 422: {"description": "Invalid quest location query"},
        503: {"description": "Quest location lookup unavailable"},
    })
    def quest_places(request: Request, response: Response, entity_id: str) -> QuestPlaces:
        private = {"Cache-Control": "private, no-store"}
        try:
            access = check_entry_read(request, response, entity_id)
        except HTTPException as exc:
            raise HTTPException(exc.status_code, exc.detail, headers=private) from exc
        if request.query_params:
            raise HTTPException(422, "地点支线查询不接受额外参数", headers=private)
        state = request.app.state
        try:
            return read_quest_places(
                state.catalog_service, state.detail_projection_service.repository,
                getattr(getattr(state, "knowledge_facade", None), "get_entry_detail", None), get_index(request),
                dataset_id=state.dataset_id, entity_id=entity_id,
                permitted=access.get("quest_places") is True and not public_read(request),
            )
        except UnknownPlaceEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条", headers=private) from exc
        except (sqlite3.Error, RepositoryVersionError, KnowledgeFacadeError, KeyError, ValueError) as exc:
            raise HTTPException(503, "地点支线暂不可用", headers=private) from exc

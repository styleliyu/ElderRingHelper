"""Read-only, local navigation from quest passages to other quest subjects."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.facade import KnowledgeFacadeError
from elden_rag.application.quest_crossings import QuestCrossings, read_quest_crossings
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.quest_crossings import QuestCrossingIndex


def _snapshot(request: Request, response: Response, member: str) -> tuple[dict[str, bool], tuple]:
    state = request.app.state
    if state.dataset_id != "eldenring" or public_read(request):
        raise HTTPException(404, "当前资料库没有该支线")
    access = check_entry_read(request, response, member)
    if access.get("quest_places") is not True or access.get("entry_links") is not True:
        raise HTTPException(404, "当前资料库没有该支线")
    search, detail = state.search_service.repository, state.detail_projection_service.repository
    for repo in (search, detail):
        if repo.verified_database_identity != file_identity(repo.database_path):
            raise RuntimeError("Quest reading changed")
    return access, (state.catalog_service, detail, state.knowledge_facade, search)


def install_quest_crossings(app: FastAPI) -> None:
    get_index = bind_reader(app, QuestCrossingIndex())
    private = {"Cache-Control": "private, no-store"}

    @app.get("/v1/entries/{entity_id}/quest-crossings", response_model=QuestCrossings, responses={
        404: {"description": "Quest unavailable"}, 422: {"description": "Invalid quest query"},
        503: {"description": "Quest mentions unavailable"},
    })
    def quest_crossings(request: Request, response: Response, entity_id: str) -> QuestCrossings:
        try:
            access, sources = _snapshot(request, response, entity_id)
            if request.query_params:
                raise HTTPException(422, "支线查询不接受额外参数")
            catalog, detail, facade, _ = sources
            if not catalog.article_for_member(entity_id):
                raise HTTPException(404, "当前资料库没有该词条")
            result = read_quest_crossings(
                catalog, detail, get_index(request), dataset_id=request.app.state.dataset_id, entity_id=entity_id,
                access=access, read_detail=facade.get_entry_detail,
            )
            _, current = _snapshot(request, response, entity_id)
            if any(before is not after for before, after in zip(sources, current)):
                raise RuntimeError("Quest reading changed")
            return result
        except HTTPException as exc:
            raise HTTPException(exc.status_code, exc.detail, headers=private) from exc
        except (sqlite3.Error, RepositoryVersionError, KnowledgeFacadeError, RuntimeError, OSError,
                AttributeError, LookupError, TypeError, ValueError) as exc:
            raise HTTPException(503, "支线人物提及暂不可用", headers=private) from exc

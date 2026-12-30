"""Local-only, pinned quest awards and separate links back to reviewed item mentions."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.quest_items import QuestItems, read_quest_items
from elden_rag.application.quest_rewards import ItemMentionReader, QuestRewards, UnknownRewardEntry, read_quest_rewards
from elden_rag.application.wiki_topics import TopicUnavailable
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.quest_rewards import QuestRewardIndex


def _item_snapshot(request: Request, response: Response) -> tuple[dict[str, bool], tuple] | None:
    state = request.app.state
    if state.dataset_id != "eldenring" or public_read(request):
        return None
    access = check_entry_read(request, response)
    if access.get("wiki_topics") is not True or access.get("quest_rewards") is not True:
        return None
    search, detail = state.search_service.repository, state.detail_projection_service.repository
    for repo in (search, detail):
        if repo.verified_database_identity != file_identity(repo.database_path):
            raise TopicUnavailable
    return access, (state.catalog_service, detail, state.knowledge_facade, search)


def install_quest_rewards(app: FastAPI) -> None:
    get_index = bind_reader(app, QuestRewardIndex())
    get_mentions = bind_reader(app, ItemMentionReader())

    @app.get("/v1/topics/quest-choices/items", response_model=QuestItems, responses={
        404: {"description": "Topic unavailable"}, 422: {"description": "Invalid topic query"},
        503: {"description": "Quest items unavailable"},
    })
    def quest_items(request: Request, response: Response) -> QuestItems:
        private = {"Cache-Control": "private, no-store"}
        try:
            snapshot = _item_snapshot(request, response)
            if snapshot is None:
                raise HTTPException(404, "当前资料库没有该专题", headers=private)
            if request.query_params:
                raise HTTPException(422, "专题查询不接受额外参数", headers=private)
            access, sources = snapshot
            catalog, detail, facade, _ = sources
            result = read_quest_items(
                catalog, detail, dataset_id=request.app.state.dataset_id, access=access,
                read_detail=getattr(facade, "get_entry_detail", None),
            )
            current = _item_snapshot(request, response)
            if current is None or any(a is not b for a, b in zip(sources, current[1])):
                raise TopicUnavailable
            return result
        except HTTPException as exc:
            raise HTTPException(exc.status_code, exc.detail, headers=private) from exc
        except (TopicUnavailable, sqlite3.Error, RepositoryVersionError, RuntimeError, OSError,
                AttributeError, LookupError, TypeError, ValueError) as exc:
            raise HTTPException(503, "步骤物品暂不可用", headers=private) from exc

    @app.get("/v1/entries/{entity_id}/quest-rewards", response_model=QuestRewards, responses={
        404: {"description": "Unknown entry"}, 422: {"description": "Invalid quest reward query"},
        503: {"description": "Quest rewards unavailable"},
    })
    def quest_rewards(request: Request, response: Response, entity_id: str) -> QuestRewards:
        private = {"Cache-Control": "private, no-store"}
        try:
            access = check_entry_read(request, response, entity_id)
        except HTTPException as exc:
            raise HTTPException(exc.status_code, exc.detail, headers=private) from exc
        if request.query_params:
            raise HTTPException(422, "奖励查询不接受额外参数", headers=private)
        state = request.app.state
        try:
            return read_quest_rewards(
                state.catalog_service, state.detail_projection_service.repository, get_index(request),
                entity_id=entity_id, dataset_id=state.dataset_id,
                permitted=access["quest_rewards"] and not public_read(request),
                read_detail=getattr(getattr(state, "knowledge_facade", None), "get_entry_detail", None),
                mention_reader=get_mentions(request) if access.get("quest_places") is True else None,
            )
        except UnknownRewardEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条", headers=private) from exc
        except (sqlite3.Error, RepositoryVersionError, KeyError, ValueError) as exc:
            raise HTTPException(503, "支线奖励暂不可用", headers=private) from exc

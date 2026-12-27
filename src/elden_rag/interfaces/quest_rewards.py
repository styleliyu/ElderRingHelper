"""Local-only, pinned quest awards and separate links back to reviewed item mentions."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.quest_rewards import ItemMentionReader, QuestRewards, UnknownRewardEntry, read_quest_rewards
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.quest_rewards import QuestRewardIndex


def install_quest_rewards(app: FastAPI) -> None:
    index = QuestRewardIndex()
    mentions = ItemMentionReader()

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
                state.catalog_service, state.detail_projection_service.repository, index,
                entity_id=entity_id, dataset_id=state.dataset_id, permitted=access["quest_rewards"],
                read_detail=getattr(getattr(state, "knowledge_facade", None), "get_entry_detail", None),
                mention_reader=mentions if access.get("quest_places") is True and not public_read(request) else None,
            )
        except UnknownRewardEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条", headers=private) from exc
        except (sqlite3.Error, RepositoryVersionError, KeyError, ValueError) as exc:
            raise HTTPException(503, "支线奖励暂不可用", headers=private) from exc

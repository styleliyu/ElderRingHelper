"""Local quest topic lookup for reviewed text mentions only."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.quest_text_items import QuestTextItems, read_quest_text_items
from elden_rag.application.wiki_topics import TopicUnavailable
from elden_rag.interfaces.quest_rewards import _item_snapshot
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.quest_item_mentions import QuestItemMentionIndex


def install_quest_text_items(app: FastAPI) -> None:
    get_index = bind_reader(app, QuestItemMentionIndex())
    private = {"Cache-Control": "private, no-store"}

    @app.get("/v1/topics/quest-choices/text-items", response_model=QuestTextItems, responses={
        404: {"description": "Topic unavailable"}, 422: {"description": "Invalid topic query"},
        503: {"description": "Quest text mentions unavailable"},
    })
    def quest_text_items(request: Request, response: Response) -> QuestTextItems:
        try:
            snapshot = _item_snapshot(request, response)
            if snapshot is None or snapshot[0].get("quest_places") is not True:
                raise HTTPException(404, "当前资料库没有该专题", headers=private)
            if request.query_params:
                raise HTTPException(422, "专题查询不接受额外参数", headers=private)
            access, sources = snapshot
            catalog, repository, facade, _ = sources
            result = read_quest_text_items(
                catalog, repository, get_index(request), dataset_id=request.app.state.dataset_id, access=access,
                read_detail=getattr(facade, "get_entry_detail", None),
            )
            current = _item_snapshot(request, response)
            if (current is None or current[0].get("quest_places") is not True
                    or any(before is not after for before, after in zip(sources, current[1]))):
                raise TopicUnavailable
            return result
        except HTTPException as exc:
            raise HTTPException(exc.status_code, exc.detail, headers=private) from exc
        except (TopicUnavailable, sqlite3.Error, RepositoryVersionError, RuntimeError, OSError,
                AttributeError, LookupError, TypeError, ValueError) as exc:
            raise HTTPException(503, "支线正文线索暂不可用", headers=private) from exc

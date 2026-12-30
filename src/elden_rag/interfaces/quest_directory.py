"""Local quest topic directory with an exact-member link for every article."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.quest_directory import QuestDirectory, QuestDirectoryReader
from elden_rag.application.wiki_topics import TopicUnavailable
from elden_rag.interfaces.quest_rewards import _item_snapshot
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.storage import RepositoryVersionError


def install_quest_directory(app: FastAPI) -> None:
    get_reader = bind_reader(app, QuestDirectoryReader())
    private = {"Cache-Control": "private, no-store"}

    def mount(request: Request, sources: tuple) -> tuple:
        _, _, facade, search = sources
        return (facade, request.app.state.detail_projection_service, search, search.build_id,
                search.verified_database_identity, search.manifest["database_sha256"])

    @app.get("/v1/topics/quest-choices/directory", response_model=QuestDirectory, responses={
        404: {"description": "Topic unavailable"}, 422: {"description": "Invalid topic query"},
        503: {"description": "Quest directory unavailable"},
    })
    def quest_directory(request: Request, response: Response) -> QuestDirectory:
        try:
            snapshot = _item_snapshot(request, response)
            if snapshot is None:
                raise HTTPException(404, "当前资料库没有该专题", headers=private)
            if request.query_params:
                raise HTTPException(422, "专题查询不接受额外参数", headers=private)
            access, sources = snapshot
            catalog, repository, facade, _ = sources
            mounted = mount(request, sources)
            result = get_reader(request).read(
                catalog, repository, dataset_id=request.app.state.dataset_id, access=access,
                read_detail=getattr(facade, "get_entry_detail", None), mount=mounted,
            )
            current = _item_snapshot(request, response)
            if (current is None or access != current[0] or mount(request, current[1]) != mounted
                    or any(a is not b for a, b in zip(sources, current[1]))):
                raise TopicUnavailable
            return result
        except HTTPException as exc:
            raise HTTPException(exc.status_code, exc.detail, headers=private) from exc
        except (TopicUnavailable, sqlite3.Error, RepositoryVersionError, RuntimeError, OSError,
                AttributeError, LookupError, TypeError, ValueError) as exc:
            raise HTTPException(503, "支线目录暂不可用", headers=private) from exc

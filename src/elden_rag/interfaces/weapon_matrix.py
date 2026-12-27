"""One local read of the recorded weapon or shield configurations for a mounted article."""
from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.weapon_matrix import UnknownMatrixEntry, WeaponMatrix, read_weapon_matrix
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.storage import RepositoryVersionError


def install_weapon_matrix(app: FastAPI) -> None:
    @app.get("/v1/entries/{entity_id}/matrix", response_model=WeaponMatrix, responses={
        404: {"description": "Unknown entry"}, 422: {"description": "Invalid matrix query"},
        503: {"description": "Matrix temporarily unavailable"},
    })
    def matrix(
        request: Request, response: Response, entity_id: str, context: Literal["shared"] = "shared",
    ) -> WeaponMatrix:
        if len(request.query_params.multi_items()) > 1 or set(request.query_params) - {"context"}:
            raise HTTPException(422, "无效的装备配置查询")
        access = check_entry_read(request, response, entity_id)
        state = request.app.state
        try:
            return read_weapon_matrix(
                state.catalog_service, state.detail_projection_service.repository,
                dataset_id=state.dataset_id, entity_id=entity_id, permitted=access["weapon_matrix"],
            )
        except UnknownMatrixEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except (sqlite3.Error, RepositoryVersionError, ValueError, KeyError) as exc:
            raise HTTPException(503, "装备配置暂不可用") from exc

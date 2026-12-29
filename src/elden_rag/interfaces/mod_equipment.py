"""On-demand, local-only Mod workbench."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.mod_equipment import ModEquipment, read_mod_equipment
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.mod_map_routes import mod_pair_available


def install_mod_equipment(app: FastAPI) -> None:
    @app.get("/v1/entries/{entity_id}/mod-equipment", response_model=ModEquipment)
    def mod_equipment(request: Request, response: Response, entity_id: str) -> ModEquipment:
        if request.query_params:
            raise HTTPException(422, "此处只接受装备编号")
        state = request.app.state
        if (state.dataset_id not in {"convergence", "the-hollow-throne"}
                or not check_entry_read(request, response, entity_id)["entry_links"]):
            raise HTTPException(404, "当前资料库不提供此项配置")
        dataset = state.dataset_id
        catalog = state.catalog_service
        detail = state.detail_projection_service.repository
        search = state.search_service.repository

        def mounted() -> bool:
            return (
                state.dataset_id == dataset and state.catalog_service is catalog
                and state.detail_projection_service.repository is catalog.repository is detail
                and state.search_service.repository is search and state.detail_enabled is True
                and state.detail_diagnostics.get("build_id") == detail.build_id
                and mod_pair_available(detail, search, dataset)
            )

        try:
            if not mounted():
                raise HTTPException(503, "当前资料版本暂不可用")
            data = read_mod_equipment(catalog, dataset, entity_id)
            if not check_entry_read(request, response, entity_id)["entry_links"] or not mounted():
                raise HTTPException(503, "当前资料版本已变更")
            if data is None:
                raise HTTPException(404, "这件装备没有可供对照的记录")
            return data
        except (sqlite3.Error, RepositoryVersionError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise HTTPException(503, "装备配置暂不可用") from exc

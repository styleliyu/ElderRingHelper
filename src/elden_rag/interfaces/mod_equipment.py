"""On-demand, local-only Mod workbench."""
from __future__ import annotations

import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.mod_equipment import ModEquipment, equipment_release, read_mod_equipment
from elden_rag.interfaces.entry_access import GameReaders, check_entry_read
from elden_rag.storage.mod_map_routes import mod_pair_available


def _release(request: Request, readers: GameReaders) -> tuple | None:
    state = request.app.state
    detail, search = readers.detail_reader, readers.rag_reader
    if (state.detail_enabled is not True or getattr(readers.search, "_closed", False)
            or getattr(readers.detail, "_closed", False)
            or state.detail_diagnostics.get("build_id") != detail.build_id
            or not mod_pair_available(detail, search, readers.dataset)):
        return None
    pair = tuple(equipment_release(repo, readers.dataset) for repo in (detail, search))
    return pair if all(pair) else None


def install_mod_equipment(app: FastAPI) -> None:
    @app.get("/v1/entries/{entity_id}/mod-equipment", response_model=ModEquipment)
    def mod_equipment(request: Request, response: Response, entity_id: str) -> ModEquipment:
        private = {"Cache-Control": "private, no-store"}
        response.headers.update(private)
        try:
            if request.query_params:
                raise HTTPException(422, "此处只接受装备编号")
            state = request.app.state
            if (state.dataset_id not in {"convergence", "the-hollow-throne"}
                    or check_entry_read(request, response, entity_id).get("entry_links") is not True):
                raise HTTPException(404, "当前资料库不提供此项配置")
            readers = GameReaders.capture(request.app)
            binding = getattr(state, "dataset_binding", None)
            release = _release(request, readers)
            if release is None or not readers.current(request.app, request):
                raise HTTPException(503, "当前资料版本暂不可用")
            data = read_mod_equipment(readers.catalog, readers.dataset, entity_id)
            if (getattr(state, "dataset_binding", None) is not binding or release != _release(request, readers)
                    or not readers.current(request.app, request)):
                raise HTTPException(503, "当前资料版本已变更")
            if data is None:
                raise HTTPException(404, "这件装备没有可供对照的记录")
            if (data.dataset_id != readers.dataset or data.entity_id != entity_id
                    or data.build_id != readers.detail_reader.build_id
                    or data.game_version != readers.detail_reader.manifest["options"]["detail_game_version"]):
                raise HTTPException(503, "当前资料版本已变更")
            return data
        except HTTPException as exc:
            exc.headers = {**(exc.headers or {}), **private}
            raise
        except (sqlite3.Error, RuntimeError, ValueError, LookupError, TypeError, AttributeError,
                OSError, OverflowError) as exc:
            raise HTTPException(503, "装备配置暂不可用", headers=private) from exc

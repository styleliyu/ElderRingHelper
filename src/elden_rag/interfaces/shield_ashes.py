"""Keep shield Ash choices on the local matrix and entry-link boundary."""
from __future__ import annotations

from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.shield_ashes import ShieldAshes, read_shield_ashes
from elden_rag.application.weapon_effects import UnknownWeaponEntry
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.interfaces.weapon_effects import _affinity_snapshot
from elden_rag.storage.shield_ashes import ShieldAshReader
from elden_rag.storage.weapon_matrix import AFFINITIES


def install_shield_ashes(app: FastAPI, project_root: Path) -> None:
    reader = bind_reader(app, ShieldAshReader(project_root))

    @app.get("/v1/entries/{entity_id}/shield-ashes", response_model=ShieldAshes)
    def shield_ashes(
        request: Request, response: Response, entity_id: str,
        affinity: str = Query(min_length=1, max_length=24), upgrade_level: int = Query(ge=0, le=25),
    ) -> ShieldAshes:
        response.headers["Cache-Control"] = "private, no-store"
        params = request.query_params
        if (affinity not in AFFINITIES or params.get("affinity") != affinity
                or len(params.multi_items()) != 2 or params.get("upgrade_level") != str(upgrade_level)):
            raise HTTPException(422, "无效的盾牌配置")
        try:
            snapshot = _affinity_snapshot(request, response, entity_id)
            catalog, repository, *_ = snapshot
            result = read_shield_ashes(
                catalog, repository, reader(request), entity_id=entity_id, affinity=affinity, level=upgrade_level,
                dataset_id=request.app.state.dataset_id, permitted=True,
            )
            if snapshot != _affinity_snapshot(request, response, entity_id):
                raise HTTPException(503, "盾牌战灰暂不可用")
            return result
        except UnknownWeaponEntry as exc:
            raise HTTPException(404, "当前资料库没有这项内容") from exc
        except (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(503, "盾牌战灰暂不可用") from exc

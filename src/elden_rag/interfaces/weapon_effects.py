"""Selected weapon configuration, gated by the local vanilla matrix permission."""
from __future__ import annotations

from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.weapon_effects import (
    EnchantableWeapons, UnknownWeaponEntry, WeaponEffects, read_enchantable_weapons, read_weapon_effects,
)
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.weapon_effects import WeaponEffectReader
from elden_rag.storage.weapon_matrix import AFFINITIES


def install_weapon_effects(app: FastAPI, project_root: Path) -> None:
    reader = WeaponEffectReader(project_root)

    @app.get("/v1/entries/{entity_id}/weapon-effects", response_model=WeaponEffects)
    def effects(
        request: Request, response: Response, entity_id: str,
        affinity: str = Query(min_length=1, max_length=24), upgrade_level: int = Query(ge=0, le=25),
    ) -> WeaponEffects:
        params = request.query_params
        if (affinity not in AFFINITIES or len(params.multi_items()) != 2
                or params.get("upgrade_level") != str(upgrade_level)):
            raise HTTPException(422, "无效的武器配置")
        access = check_entry_read(request, response, entity_id)
        state = request.app.state
        try:
            return read_weapon_effects(
                state.catalog_service, state.detail_projection_service.repository, reader,
                dataset_id=state.dataset_id, entity_id=entity_id, affinity=affinity, level=upgrade_level,
                permitted=access["weapon_matrix"],
            )
        except UnknownWeaponEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except (sqlite3.Error, RepositoryVersionError, OSError, ValueError, KeyError) as exc:
            raise HTTPException(503, "武器动作与效果暂不可用") from exc

    @app.get("/v1/entries/{entity_id}/enchantable-weapons", response_model=EnchantableWeapons)
    def enchantable_weapons(
        request: Request, response: Response, entity_id: str,
        affinity: str | None = Query(default=None, min_length=1, max_length=24),
        weapon_type: int | None = Query(default=None, ge=0, le=255),
        limit: int = Query(default=5, ge=1, le=50),
        cursor: str | None = Query(default=None, min_length=1, max_length=2048, pattern=r"^[A-Za-z0-9_-]+$"),
    ) -> EnchantableWeapons:
        params = request.query_params
        if (len(params.multi_items()) != len(params) or set(params) - {"affinity", "weapon_type", "limit", "cursor"}
                or (affinity is not None and affinity not in AFFINITIES)
                or ("weapon_type" in params and params["weapon_type"] != str(weapon_type))
                or ("limit" in params and params["limit"] != str(limit))):
            raise HTTPException(422, "无效的附魔武器筛选条件")
        access = check_entry_read(request, response, entity_id)
        state = request.app.state
        try:
            return read_enchantable_weapons(
                state.catalog_service, state.detail_projection_service.repository, reader,
                dataset_id=state.dataset_id, entity_id=entity_id, affinity=affinity, weapon_type=weapon_type,
                limit=limit, cursor=cursor, permitted=access["weapon_matrix"],
            )
        except UnknownWeaponEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except CursorError:
            raise
        except (sqlite3.Error, RepositoryVersionError, OSError, ValueError, KeyError) as exc:
            raise HTTPException(503, "可附魔武器暂不可用") from exc

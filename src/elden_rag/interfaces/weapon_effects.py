"""Selected weapon configuration, gated by the local vanilla matrix permission."""
from __future__ import annotations

from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.weapon_affinities import AffinityOptions, read_affinity_options
from elden_rag.application.weapon_effects import (
    EnchantableWeapons, UnknownWeaponEntry, WeaponEffects, read_enchantable_weapons, read_weapon_effects,
)
from elden_rag.application.weapon_matrix import UnknownMatrixEntry
from elden_rag.application.weapon_smithing import WeaponSmithing, read_weapon_smithing
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.interfaces.weapon_matrix import weapon_permission, weapon_snapshot
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.weapon_effects import WeaponEffectReader
from elden_rag.storage.weapon_matrix import AFFINITIES
from elden_rag.storage.weapon_smithing import WeaponSmithingReader


def _affinity_snapshot(request: Request, response: Response, entity_id: str) -> tuple:
    return weapon_snapshot(request, response, entity_id, unavailable="武器质变资料暂不可用")


def install_weapon_effects(app: FastAPI, project_root: Path) -> None:
    reader = bind_reader(app, WeaponEffectReader(project_root))
    smith = bind_reader(app, WeaponSmithingReader(project_root))

    @app.get("/v1/entries/{entity_id}/affinity-options", response_model=AffinityOptions)
    def affinity_options(
        request: Request, response: Response, entity_id: str, upgrade_level: int = Query(ge=0, le=25),
    ) -> AffinityOptions:
        response.headers["Cache-Control"] = "private, no-store"
        if request.query_params.multi_items() != [("upgrade_level", str(upgrade_level))]:
            raise HTTPException(422, "无效的武器强化等级")
        try:
            snapshot = _affinity_snapshot(request, response, entity_id)
            catalog, repository, *_ = snapshot
            result = read_affinity_options(
                catalog, repository, reader(request), dataset_id="eldenring", entity_id=entity_id,
                level=upgrade_level, permitted=True,
            )
            if snapshot != _affinity_snapshot(request, response, entity_id):
                raise HTTPException(503, "武器质变资料暂不可用")
            return result
        except (UnknownWeaponEntry, UnknownMatrixEntry) as exc:
            raise HTTPException(404, "当前资料库没有这项内容") from exc
        except (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(503, "武器质变资料暂不可用") from exc

    @app.get("/v1/entries/{entity_id}/smithing", response_model=WeaponSmithing)
    def smithing(
        request: Request, response: Response, entity_id: str,
        affinity: str = Query(min_length=1, max_length=24),
        from_level: int = Query(ge=0, le=25), to_level: int | None = Query(None, ge=0, le=25),
    ) -> WeaponSmithing:
        params = request.query_params
        if (affinity not in AFFINITIES or len(params.multi_items()) != 2 + (to_level is not None)
                or params.get("from_level") != str(from_level)
                or (to_level is not None and params.get("to_level") != str(to_level))):
            raise HTTPException(422, "无效的强化区间")
        state = request.app.state
        try:
            with weapon_permission(request, response, entity_id) as permitted:
                return read_weapon_smithing(
                    state.catalog_service, state.detail_projection_service.repository, smith(request),
                    dataset_id=state.dataset_id, entity_id=entity_id, affinity=affinity,
                    from_level=from_level, to_level=to_level, permitted=permitted,
                )
        except UnknownWeaponEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except (sqlite3.Error, RepositoryVersionError, OSError, ValueError, KeyError) as exc:
            raise HTTPException(503, "强化用料暂不可用") from exc

    @app.get("/v1/entries/{entity_id}/weapon-effects", response_model=WeaponEffects)
    def effects(
        request: Request, response: Response, entity_id: str,
        affinity: str = Query(min_length=1, max_length=24), upgrade_level: int = Query(ge=0, le=25),
    ) -> WeaponEffects:
        params = request.query_params
        if (affinity not in AFFINITIES or len(params.multi_items()) != 2
                or params.get("upgrade_level") != str(upgrade_level)):
            raise HTTPException(422, "无效的武器配置")
        state = request.app.state
        try:
            with weapon_permission(request, response, entity_id) as permitted:
                return read_weapon_effects(
                    state.catalog_service, state.detail_projection_service.repository, reader(request),
                    dataset_id=state.dataset_id, entity_id=entity_id, affinity=affinity, level=upgrade_level,
                    permitted=permitted,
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
        state = request.app.state
        try:
            with weapon_permission(request, response, entity_id) as permitted:
                return read_enchantable_weapons(
                    state.catalog_service, state.detail_projection_service.repository, reader(request),
                    dataset_id=state.dataset_id, entity_id=entity_id, affinity=affinity, weapon_type=weapon_type,
                    limit=limit, cursor=cursor, permitted=permitted,
                )
        except UnknownWeaponEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except CursorError:
            raise
        except (sqlite3.Error, RepositoryVersionError, OSError, ValueError, KeyError) as exc:
            raise HTTPException(503, "可附魔武器暂不可用") from exc

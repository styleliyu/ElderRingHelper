"""Local-only elemental weapon lookup on the active vanilla release."""
from __future__ import annotations

import re
import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.elemental_weapons import ElementField, ElementalWeapons, read_elemental_weapons
from elden_rag.application.weapon_effects import UnknownWeaponEntry
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.weapon_effects import _approved
from elden_rag.storage.weapon_matrix import vanilla_matrix_version

_UNAVAILABLE = "属性武器资料暂不可用"
_HIDDEN = "当前资料库没有这项内容"


def _snapshot(request: Request, response: Response) -> tuple:
    state = request.app.state
    if public_read(request) or state.dataset_id != "eldenring" or state.detail_enabled is not True:
        raise HTTPException(404, _HIDDEN)
    access = check_entry_read(request, response)
    if access.get("weapon_matrix") is not True or access.get("entry_links") is not True:
        raise HTTPException(404, _HIDDEN)
    catalog = state.catalog_service
    detail = state.detail_projection_service.repository
    search = state.search_service.repository
    if vanilla_matrix_version(detail) != "1.17.1":
        raise HTTPException(404, _HIDDEN)
    if (catalog.repository is not detail or catalog.build_id != detail.build_id
            or state.detail_diagnostics.get("build_id") != detail.build_id or getattr(catalog, "_closed", False)
            or any(getattr(repo, "_closed", False) or getattr(repo, "_overlay_mode", False)
                   or repo.manifest.get("active_build_id") != repo.build_id
                   or repo.verified_database_identity != file_identity(repo.database_path)
                   for repo in (detail, search)) or not _approved(detail)):
        raise HTTPException(503, _UNAVAILABLE)
    return (
        catalog, detail, search, detail.build_id, search.build_id,
        detail.verified_database_identity, search.verified_database_identity,
        detail.manifest["database_sha256"], search.manifest["database_sha256"],
    )


def install_elemental_weapons(app: FastAPI) -> None:
    @app.get("/v1/elemental-weapons", response_model=ElementalWeapons)
    def elemental_weapons(
        request: Request, response: Response, field: ElementField, level: str = "0",
    ) -> ElementalWeapons:
        response.headers["Cache-Control"] = "private, no-store"
        params = request.query_params
        if (set(params) - {"field", "level"} or len(params.multi_items()) != len(params)
                or not re.fullmatch(r"max|[0-9]|1[0-9]|2[0-5]", level)):
            raise HTTPException(422, "无效的攻击属性或强化等级")
        try:
            snapshot = _snapshot(request, response)
            catalog, repository, *_ = snapshot
            result = read_elemental_weapons(
                catalog, repository, dataset_id="eldenring", field=field, permitted=True,
                level="max" if level == "max" else int(level),
            )
            if snapshot != _snapshot(request, response) or result.build_id != snapshot[3]:
                raise HTTPException(503, _UNAVAILABLE)
            return result
        except UnknownWeaponEntry as exc:
            raise HTTPException(404, _HIDDEN) from exc
        except (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(503, _UNAVAILABLE) from exc

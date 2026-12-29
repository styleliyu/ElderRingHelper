"""Local links between a recipe and the cookbook that lists its product."""
from __future__ import annotations

import re
import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.cookbook_recipes import CookbookRecipes, read_cookbook_recipes
from elden_rag.application.weapon_effects import UnknownWeaponEntry
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.overlay import file_identity

_PRIVATE = {"Cache-Control": "private, no-store"}
_HIDDEN = "当前资料库没有这项内容"


def _sources(request: Request, response: Response, entity_id: str) -> tuple:
    state = request.app.state
    if (public_read(request) or state.dataset_id != "eldenring" or state.detail_enabled is not True
            or state.detail_diagnostics.get("crafting_ready") is not True
            or check_entry_read(request, response, entity_id).get("entry_links") is not True):
        raise HTTPException(404, _HIDDEN)
    catalog = state.catalog_service
    detail = state.detail_projection_service.repository
    search = state.search_service.repository
    if (state.detail_diagnostics.get("build_id") != detail.build_id or getattr(catalog, "_closed", False)
            or any(getattr(repo, "_closed", False) or repo.manifest.get("active_build_id") != repo.build_id
                   or repo.verified_database_identity != file_identity(repo.database_path)
                   for repo in (detail, search))):
        raise RuntimeError("crafting sources changed")
    return (
        catalog, detail, search, detail.build_id, search.build_id,
        detail.verified_database_identity, search.verified_database_identity,
        detail.manifest["database_sha256"], search.manifest["database_sha256"],
    )


def install_cookbook_recipes(app: FastAPI) -> None:
    @app.get("/v1/entries/{entity_id}/cookbook-recipes", response_model=CookbookRecipes)
    def cookbook_recipes(entity_id: str, request: Request, response: Response) -> CookbookRecipes:
        try:
            before = _sources(request, response, entity_id)
            if request.query_params or not re.fullmatch(r"er:(?:goods|weapon):[1-9][0-9]{0,9}", entity_id):
                raise HTTPException(422, "请选择成品或制作笔记")
            result = read_cookbook_recipes(
                before[0], before[1], dataset_id="eldenring", entity_id=entity_id, permitted=True,
            )
            if (result.entity_id != entity_id or result.build_id != before[3]
                    or _sources(request, response, entity_id) != before):
                raise RuntimeError("crafting sources changed")
            return result
        except HTTPException as exc:
            raise HTTPException(exc.status_code, exc.detail, headers=_PRIVATE) from exc
        except UnknownWeaponEntry as exc:
            raise HTTPException(404, _HIDDEN, headers=_PRIVATE) from exc
        except (AttributeError, LookupError, OSError, RepositoryVersionError, RuntimeError,
                TypeError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(503, "制作笔记暂不可用", headers=_PRIVATE) from exc

"""One local read of the recorded weapon or shield configurations for a mounted article."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import sqlite3
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.weapon_matrix import UnknownMatrixEntry, WeaponMatrix, read_weapon_matrix
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.weapon_matrix import vanilla_matrix_version, weapon_manifest_active


def _release_pair(request: Request) -> tuple:
    state = request.app.state
    catalog = state.catalog_service
    detail = state.detail_projection_service.repository
    search = state.search_service.repository
    if (catalog.repository is not detail or catalog.build_id != detail.build_id or getattr(catalog, "_closed", False)
            or vanilla_matrix_version(detail) != "1.17.1" or not weapon_manifest_active(search.manifest)):
        return ()
    for repo in (detail, search):
        path = getattr(repo, "database_path", None)
        if (getattr(repo, "_closed", False) or getattr(repo, "_overlay_mode", False)
                or path is None or repo.manifest.get("active_build_id") != repo.build_id
                or repo.verified_database_identity is None or repo.verified_database_identity != file_identity(path)):
            return ()
    return (
        catalog, detail, search, detail.build_id, search.build_id,
        detail.verified_database_identity, search.verified_database_identity,
        detail.manifest["database_sha256"], search.manifest["database_sha256"],
        detail.manifest.get("manifest_sha256"), search.manifest.get("manifest_sha256"),
    )


def weapon_snapshot(
    request: Request, response: Response, entity_id: str | None = None, *, unavailable: str,
) -> tuple:
    """Require a fully mounted local pair for the standalone and affinity views."""
    state = request.app.state
    hidden = "当前资料库没有这项内容"
    if public_read(request) or state.dataset_id != "eldenring" or state.detail_enabled is not True:
        raise HTTPException(404, hidden)
    access = check_entry_read(request, response, entity_id)
    if access.get("weapon_matrix") is not True or access.get("entry_links") is not True:
        raise HTTPException(404, hidden)
    snapshot = _release_pair(request)
    if not snapshot or state.detail_diagnostics.get("build_id") != snapshot[3]:
        raise HTTPException(503, unavailable)
    return snapshot


@contextmanager
def weapon_permission(request: Request, response: Response, entity_id: str) -> Iterator[bool]:
    """Keep the existing no_data response on denial. Recheck before publishing an approved read."""
    def snapshot() -> tuple:
        access = check_entry_read(request, response, entity_id)
        return _release_pair(request) if access.get("weapon_matrix") is True else ()

    before = snapshot()
    yield bool(before)
    if before and before != snapshot():
        raise HTTPException(503, "装备配置暂不可用")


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
        state = request.app.state
        try:
            with weapon_permission(request, response, entity_id) as permitted:
                return read_weapon_matrix(
                    state.catalog_service, state.detail_projection_service.repository,
                    dataset_id=state.dataset_id, entity_id=entity_id, permitted=permitted,
                )
        except UnknownMatrixEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条") from exc
        except (sqlite3.Error, RepositoryVersionError, OSError, ValueError, KeyError) as exc:
            raise HTTPException(503, "装备配置暂不可用") from exc

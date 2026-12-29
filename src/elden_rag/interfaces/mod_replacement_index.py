"""Local-only search across the base game and one mounted guide."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
import sqlite3
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.mod_replacement_index import ReplacementLibrary, ReplacementPage, replacement_index
from elden_rag.domain.dataset import Publication
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.interfaces.entry_access import GuideReading, _approved_game, guide_mentions_available
from elden_rag.interfaces.public_read import public_read
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.repository import RepositoryVersionError


_PRIVATE = {"Cache-Control": "private, no-store"}
_BASE = "eldenring"
_READ_ERRORS = (AttributeError, KeyError, OSError, TypeError, ValueError, sqlite3.Error, RepositoryVersionError)


@dataclass(frozen=True, slots=True)
class _Pair:
    base: ReplacementLibrary
    guide: ReplacementLibrary
    cards: GuideReading
    mounts: tuple[object, ...]


def _library(
    app: FastAPI, dataset: str, publication: Publication, choice: dict[str, Any],
) -> ReplacementLibrary | None:
    state = app.state
    caps = choice["capabilities"]
    edition = publication.identity.release
    catalog = state.catalog_service
    rag, detail = state.search_service.repository, state.detail_projection_service.repository
    if (state.dataset_id != dataset or publication.identity.dataset != dataset
            or publication.identity.game != _BASE or publication.baseline is not None
            or choice.get("release") != publication.identity.model_dump()
            or choice.get("version") not in (None, edition) or choice.get("available") is not True
            or caps.get("catalog") is not True or caps.get("detail") is not True
            or caps.get("catalog_names_only") or not state.detail_enabled
            or state.knowledge_facade is None or catalog._closed or catalog.repository is not detail
            or catalog.build_id != detail.build_id or state.detail_diagnostics["build_id"] != detail.build_id
            or detail.manifest["options"]["detail_game_version"] != edition
            or (dataset == _BASE and edition != DETAIL_GAME_VERSION)
            or not isinstance(state.mod_replacements, Mapping) or not state.mod_replacements):
        return None
    for repo, digest in ((rag, publication.rag_sha256), (detail, publication.detail_sha256)):
        if (repo._closed or repo.manifest["active_build_id"] != repo.build_id
                or repo.manifest["database_sha256"] != digest
                or repo.verified_database_identity != file_identity(repo.database_path)):
            return None
    return ReplacementLibrary(dataset, edition, catalog, state.mod_replacements)


def _mounted(request: Request, dataset: str) -> _Pair | None:
    root = request.app
    if public_read(request) or not _approved_game(root, request, dataset_id=_BASE):
        return None
    child = root.state.dataset_apps.get(dataset)
    if child is None or not guide_mentions_available(child, request):
        return None
    choices = root.state.dataset_choices(False)
    base_choice, = (row for row in choices if row["id"] == _BASE)
    guide_choice, = (row for row in choices if row["id"] == dataset)
    publications = root.state.dataset_publications
    base = _library(root, _BASE, publications[_BASE], base_choice)
    guide = _library(child, dataset, publications[dataset], guide_choice)
    if not base or not guide or guide_choice.get("version") != guide.version:
        return None
    mounts = tuple(
        obj for state in (root.state, child.state) for obj in (
            state.search_service, state.search_service.repository, state.detail_projection_service,
            state.detail_projection_service.repository, state.knowledge_facade, state.catalog_service,
            state.mod_replacements, publications[state.dataset_id],
        )
    )
    return _Pair(base, guide, child.state.guide_reading, (child, child.state.guide_reading, *mounts))


def install_mod_replacement_index(app: FastAPI) -> None:
    if app.state.dataset_id != _BASE:
        return

    @app.get("/v1/mod-replacements")
    def mod_replacements(
        request: Request, response: Response,
        dataset: Annotated[str, Query(pattern=r"^[a-z][a-z0-9-]*-guide$", max_length=48)],
        q: Annotated[str, Query(max_length=100)] = "",
        entity_type: Annotated[str | None, Query(pattern=r"^[a-z][a-z0-9_]*$", max_length=48)] = None,
        entity_id: Annotated[list[str] | None, Query(max_length=100)] = None,
        offset: Annotated[int, Query(ge=0, le=100000)] = 0,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> ReplacementPage:
        response.headers.update(_PRIVATE)
        ids = frozenset(entity_id or ())
        pattern = rf"er:[a-z][a-z0-9_]*:(?:[0-9]+|{re.escape(dataset)}-[a-z0-9]+(?:-[a-z0-9]+)*)"
        params = request.query_params
        if (set(params) - {"dataset", "q", "entity_type", "entity_id", "offset", "limit"}
                or any(key != "entity_id" and len(params.getlist(key)) > 1 for key in params)
                or not q.replace("\u3000", " ").isprintable()
                or any(len(eid) > 256 or not re.fullmatch(pattern, eid) for eid in ids)):
            raise HTTPException(422, "请检查替换目录的筛选条件", headers=_PRIVATE)
        try:
            before = _mounted(request, dataset)
            if before is None:
                raise HTTPException(404, "当前资料库没有这项内容", headers=_PRIVATE)
            page = replacement_index(
                before.base, before.guide, before.cards.items, q=q, entity_type=entity_type,
                entity_ids=ids, offset=offset, limit=limit,
            )
            after = _mounted(request, dataset)
            if after is None or any(a is not b for a, b in zip(before.mounts, after.mounts, strict=True)):
                raise HTTPException(404, "当前资料库没有这项内容", headers=_PRIVATE)
            return page
        except _READ_ERRORS as exc:
            raise HTTPException(503, "替换目录暂不可用", headers=_PRIVATE) from exc

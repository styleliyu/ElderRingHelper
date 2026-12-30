"""Local topic indexes and a separate, catalogue-only editorial reading list."""
from __future__ import annotations

import re
import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from elden_rag.application import API_SCHEMA_VERSION
from elden_rag.application.entry_chapters import displayable
from elden_rag.application.topic_collections import has_collection_candidate, read_listed_collections
from elden_rag.application.wiki_topics import (
    CollectionAcquisitions, CollectionNotFound, read_collection_acquisitions,
    QuestChoiceTopic, RemembranceTopic, TopicCollections, TopicDirectory, TopicReader, TopicRoute, TopicUnavailable, WikiTopics,
)
from elden_rag.config import Profile
from elden_rag.interfaces.entry_access import GameReaders, check_entry_read
from elden_rag.interfaces.public_read import listed_identity, public_read
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.repository import active_manifest


_ERRORS = {404: "当前资料库没有该专题", 422: "专题查询不接受额外参数", 503: "专题资料暂不可用"}
_RESPONSES = {status: {"description": message} for status, message in _ERRORS.items()}
# Source-only deployments do not ship the local entry capability configuration.
_EDITION = "1.17.1"
_READING_RAG = ("p1-d2fe4baf7e0b5b1e", "3f5f2275d8f6d828d9befcd9fbf70f7e3b8fc036ddb27e557c6806a27bbd1a74")
_READING_DETAIL = ("p5-41657e2e69d7897f", "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed")


def _error(status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status, headers={"Cache-Control": "private, no-store"},
        content={
            "schema_version": API_SCHEMA_VERSION, "build_id": None,
            "code": "index_not_ready" if status == 503 else "invalid_request", "message": _ERRORS[status],
        },
    )


def _reading_snapshot(app: FastAPI) -> tuple:
    """Bind the visible catalogue to the reviewed base game pair, independently of local access."""
    state = app.state
    catalog = state.catalog_service
    search, detail = state.search_service, state.detail_projection_service
    if (state.dataset_id != "eldenring" or state.detail_enabled is not True
            or state.detail_diagnostics.get("status") != "ready" or state.knowledge_facade is None
            or catalog.repository is not detail.repository or catalog.build_id != detail.repository.build_id
            or getattr(catalog, "_closed", False)):
        raise TopicUnavailable
    identities = []
    for pin, service in ((_READING_RAG, search), (_READING_DETAIL, detail)):
        repo = service.repository
        manifest = repo.manifest
        if (service.profile is not Profile.LOCAL_FULL or service.serving_dataset_id != "eldenring"
                or repo.public_only is not False or repo.is_mod_guide is not False or getattr(repo, "_closed", False)
                or getattr(repo, "_overlay_mode", False) or manifest.get("overlay_base") is not None
                or not _local_record(manifest) or not displayable(manifest)
                or manifest.get("active_build_id") != repo.build_id
                or (repo.build_id, manifest["database_sha256"]) != pin
                or repo.verified_database_identity != file_identity(repo.database_path)):
            raise TopicUnavailable
        identities.append((repo, repo.verified_database_identity))
    options = detail.repository.manifest["options"]
    baseline = detail.repository.manifest["rag_baseline"]
    if (options.get("detail_game_version") != _EDITION or not displayable(options) or not displayable(baseline)
            or (baseline["build_id"], baseline["database_sha256"]) != _READING_RAG):
        raise TopicUnavailable
    publications = state.dataset_publications
    site, = (item for item in state.public_catalogs if item.dataset_id == "eldenring")
    if site.release != _EDITION and (publications or site.release is not None):
        raise TopicUnavailable
    if publications:
        base = publications["eldenring"]
        if (base.identity.dataset != "eldenring" or base.identity.release != _EDITION
                or base.rag_sha256 != _READING_RAG[1] or base.detail_sha256 != _READING_DETAIL[1]):
            raise TopicUnavailable
    return catalog, site, tuple(identities)


def _matching_article(request: Request) -> str | None:
    values = request.query_params.getlist("article")
    if len(values) == 1 and len(request.query_params) == 1 and len(values[0]) <= 192:
        if re.fullmatch(r"er:[a-z0-9_]+:[A-Za-z0-9][A-Za-z0-9._:-]*", values[0]):
            return values[0]
    return None


def _reading_collections(
    app: FastAPI, *, article: str | None = None, allow_empty: bool = False,
) -> TopicCollections | None:
    try:
        if article is not None and not allow_empty and not has_collection_candidate(article):
            return None
        snapshot = _reading_snapshot(app)
        catalog, site, _ = snapshot
        items = read_listed_collections(catalog, lambda eid, row: (
            listed_identity(catalog, eid, row) == eid and site.can_link(eid)
        ), article=article)
        if not items and not allow_empty:
            return None
        current = _reading_snapshot(app)
        # PublicCatalog equality omits the live entry_visible callback.
        if snapshot == current and current[1] is site:
            return TopicCollections(dataset_id="eldenring", build_id=catalog.build_id, items=items)
    except (TopicUnavailable, AttributeError, LookupError, TypeError, ValueError, OSError, RuntimeError, sqlite3.Error):
        pass
    return None


def reading_collections_available(app: FastAPI) -> bool:
    return _reading_collections(app) is not None


def install_wiki_topics(app: FastAPI) -> None:
    get_reader = bind_reader(app, TopicReader())

    def read(request: Request, response: Response, topic: TopicRoute | None, *,
             slug: str | None = None, directory: bool = False):
        try:
            access = check_entry_read(request, response)
        except HTTPException:
            return _error(503)
        state = request.app.state
        if state.dataset_id != "eldenring" or public_read(request):
            return _error(404)
        if access.get("wiki_topics") is not True:
            # A withdrawn local edition can be restored. Keep its failure
            # distinct from a missing topic without revealing it to public readers.
            for service in (state.detail_projection_service, getattr(state, "search_service", None)):
                repo = getattr(service, "repository", None)
                manifest = getattr(repo, "manifest", None)
                if isinstance(manifest, dict) and not active_manifest(manifest, getattr(repo, "build_id", None)):
                    return _error(503)
            return _error(404)
        if slug is not None and (
            access.get("map_routes") is not True or getattr(state, "detail_enabled", None) is not True
        ):
            return _error(404)
        article = _matching_article(request) if topic == "collections" and slug is None and not directory else None
        if request.query_params and not article:
            return _error(422)
        try:
            readers = GameReaders.capture(request.app)
            if slug is not None:
                catalog = state.catalog_service
                facade = getattr(state, "knowledge_facade", None)
                result = read_collection_acquisitions(
                    catalog, state.detail_projection_service.repository, dataset_id=state.dataset_id,
                    access=access, slug=slug, lookup=getattr(facade, "get_entry_detail", None),
                )
                current = check_entry_read(request, response)
                if (not readers.current(request.app, request) or facade is not getattr(state, "knowledge_facade", None)
                        or current.get("map_routes") is not True or current.get("wiki_topics") is not True
                        or getattr(state, "detail_enabled", None) is not True or public_read(request)):
                    return _error(503)
                return result
            catalog, repo = state.catalog_service, state.detail_projection_service.repository
            result = get_reader(request).read(
                catalog, repo, dataset_id=state.dataset_id, access=access, topic=topic, article=article, directory=directory,
            )
            if not readers.current(request.app, request):
                return _error(503)
            current = check_entry_read(request, response)
            if any(current.get(key) != access.get(key) for key in ("wiki_topics", "map_routes", "quest_rewards")):
                return _error(503)
            return result
        except CollectionNotFound:
            return _error(404)
        except (TopicUnavailable, HTTPException):
            return _error(503)

    @app.get("/v1/reading/collections", response_model=TopicCollections, responses=_RESPONSES)
    def reading_collections(request: Request, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        article = _matching_article(request)
        if request.query_params and not article:
            return _error(422)
        return _reading_collections(request.app, article=article, allow_empty=bool(article)) or _error(404)

    @app.get("/v1/topics", response_model=WikiTopics, responses=_RESPONSES)
    def wiki_topics(request: Request, response: Response):
        return read(request, response, None)

    @app.get("/v1/topics/remembrances", response_model=RemembranceTopic, responses=_RESPONSES)
    def topic_remembrances(request: Request, response: Response):
        return read(request, response, "remembrances")

    @app.get("/v1/topics/quest-choices", response_model=QuestChoiceTopic, responses=_RESPONSES)
    def topic_quest_choices(request: Request, response: Response):
        return read(request, response, "quest-choices")

    @app.get("/v1/topics/collections", response_model=TopicCollections, responses=_RESPONSES)
    def topic_collections(request: Request, response: Response):
        return read(request, response, "collections")

    @app.get("/v1/topics/collections/directory", response_model=TopicDirectory, responses=_RESPONSES)
    def topic_directory(request: Request, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        return read(request, response, "collections", directory=True)

    @app.get("/v1/topics/collections/{slug}/acquisitions", response_model=CollectionAcquisitions, responses=_RESPONSES)
    def collection_acquisitions(slug: str, request: Request, response: Response):
        return read(request, response, "collections", slug=slug)

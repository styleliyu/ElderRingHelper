"""Request-scoped access to installed game and guide editions."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
import ipaddress
import json
import os
from pathlib import Path
import sqlite3
from types import MappingProxyType
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application import FacadeErrorCode, KnowledgeFacadeError
from elden_rag.application.catalog import CatalogService
from elden_rag.application.mechanic_links import MECHANIC_LINK_IDS, mechanic_links
from elden_rag.application.place_variants import attach_place_variants
from elden_rag.application.search_service import SearchService
from elden_rag.application.starting_gear import (
    STARTING_GEAR_TYPES, attach_starting_gear_names, is_starting_gear_candidate, starting_gear_links,
)
from elden_rag.config import Profile
from elden_rag.domain.dataset import Publication
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest, MechanicLink, StartingGearLink
from elden_rag.domain.mod_items import ModItem
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.armor_slots import reviewed_armor_build, verified_armor_slot
from elden_rag.storage.local_repairs import LocalRepairPair
from elden_rag.storage.map_routes import _local_record, vanilla_routes_available
from elden_rag.storage.mod_map_routes import mod_pair_available
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.provided_items import vanilla_provided_items_available
from elden_rag.storage.quest_places import vanilla_quest_places_available
from elden_rag.storage.quest_rewards import vanilla_rewards_available
from elden_rag.storage.repository import active_manifest as _active_manifest
from elden_rag.storage.weapon_matrix import vanilla_matrix_version


def _verified_file(reader: Any) -> bool:
    """Recheck the open-time identity when the reader is backed by a file."""
    expected = reader.verified_database_identity
    path = getattr(reader, "database_path", None)
    return expected is not None and (path is None or file_identity(path) == expected)


def _reader_current(reader: object | None, build: str | None, digest: str | None) -> bool:
    if reader is None:
        return True
    try:
        manifest = getattr(reader, "manifest", None)
        return (
            getattr(reader, "_closed", False) is not True and getattr(reader, "build_id", build) == build
            and (not isinstance(manifest, Mapping) or (
                _active_manifest(manifest, build)
                and (digest is None or manifest.get("database_sha256") == digest)
            ))
        )
    except (RepositoryVersionError, OSError, sqlite3.Error):
        return False


def public_search_bound(service: Any, reader: Any, *, allow_deferred: bool = False) -> bool:
    """Only the verified release can supply inputs to its public retrieval pipeline."""
    try:
        if (service.hybrid_engine is not None or service.vector_retriever is not None
                or service.evidence_hydrator is not None or service.mod_fact_lookup is not None):
            return False
        # Only SearchService has the known deferred, repository-bound factory.
        # If the operation constructs it, active_facade_read checks again on exit.
        if allow_deferred and type(service) is SearchService and "retrievers" not in vars(service):
            return True
        return all(getattr(item, "repository", None) is reader for item in service.retrievers.values())
    except (AttributeError, TypeError, RuntimeError, RepositoryVersionError, OSError, sqlite3.Error):
        return False


@contextmanager
def active_facade_read(facade: Any, *, component: str | None = None) -> Iterator[None]:
    """Pin the search reader and the projection used by this particular operation."""
    def bindings() -> tuple[tuple[Any, ...], tuple[Any, ...]]:
        service = getattr(facade, "search_service", None)
        target = getattr(facade, component, None) if component else None
        projection = getattr(target, "search_service", None)
        # Graph and crafting may be constructed from a repository directly.
        return (service, target, projection), (
            getattr(service, "repository", None), getattr(service, "quest_projection_repository", None),
            getattr(projection, "repository", None), getattr(target, "repository", None),
        )

    try:
        services, readers = bindings()
        versions = [
            (item, getattr(item, "build_id", None), getattr(item, "public_only", False) is True)
            for index, item in enumerate(readers)
            if item is not None and all(item is not previous for previous in readers[:index])
        ]
    except (RepositoryVersionError, OSError, sqlite3.Error) as exc:
        raise KnowledgeFacadeError(FacadeErrorCode.DATA_UNAVAILABLE) from exc
    if len(versions) > 1 and any(public for _, _, public in versions):
        raise KnowledgeFacadeError(FacadeErrorCode.DATA_UNAVAILABLE)

    def check() -> None:
        now, current = bindings()
        if (any(a is not b for a, b in zip(services + readers, now + current, strict=True))
                or any(getattr(service, "_closed", False) is True for service in services)):
            raise KnowledgeFacadeError(FacadeErrorCode.DATA_UNAVAILABLE)
        for item, build, public in versions:
            if (not _reader_current(item, build, None)
                    or (getattr(item, "public_only", False) is True) != public
                    or public and getattr(item, "verified_public_release", False) is not True):
                raise KnowledgeFacadeError(FacadeErrorCode.DATA_UNAVAILABLE)
        if readers[0] is not None and getattr(readers[0], "public_only", False) is True:
            if not public_search_bound(services[0], readers[0], allow_deferred=True):
                raise KnowledgeFacadeError(FacadeErrorCode.DATA_UNAVAILABLE)

    check()
    yield
    check()


@dataclass(frozen=True, slots=True)
class DatasetBinding:
    """A mounted app and the edition whose metadata was verified for it."""

    root: FastAPI
    key: str
    app: FastAPI
    publication: Publication | None
    catalog: CatalogService | None
    repository: object | None
    build_id: str | None
    search_repository: object | None
    search_build: str | None

    @classmethod
    def capture(cls, root: FastAPI, key: str, app: FastAPI) -> DatasetBinding:
        catalog = getattr(app.state, "catalog_service", None)
        publication = getattr(root.state, "dataset_publications", {}).get(key)
        reader = getattr(getattr(app.state, "search_service", None), "repository", None)
        return cls(root, key, app, publication, catalog, getattr(catalog, "repository", None),
                   getattr(catalog, "build_id", None), reader, getattr(reader, "build_id", None))

    def mounted(self) -> bool:
        site = self.root if self.key == "eldenring" else self.root.state.dataset_apps.get(self.key)
        return (
            site is self.app and getattr(site.state, "dataset_id", self.key) == self.key
            and getattr(self.root.state, "dataset_publications", {}).get(self.key) == self.publication
        )

    def catalog_attached(self) -> bool:
        """Check the mounted services and catalogue before consulting their readers."""
        current = getattr(self.app.state, "catalog_service", None)
        # A standalone catalogue can be reprojected on the same open reader.
        # A registered edition also owns bindings specific to its original projection.
        if current is not self.catalog and (
            self.publication is not None or self.repository is None or not self.build_id
        ):
            return False
        if self.publication is not None:
            search = getattr(getattr(self.app.state, "search_service", None), "repository", None)
            detail = getattr(getattr(self.app.state, "detail_projection_service", None), "repository", None)
            if search is not self.search_repository or self.repository is not None and detail is not self.repository:
                return False
        return (
            self.mounted() and current is not None
            and getattr(current, "repository", None) is self.repository
            and getattr(current, "build_id", None) == self.build_id
            and getattr(current, "_closed", False) is not True
        )

    def catalog_available(self) -> bool:
        if not self.catalog_attached():
            return False
        if self.publication is None:
            # A standalone app can use a separate search database without a
            # registered pair of digests. It still honours both withdrawals.
            service = getattr(self.app.state, "search_service", None)
            detail = getattr(self.app.state, "detail_projection_service", None)
            search = getattr(service, "repository", None)
            if (search is None and self.search_repository is not None
                    or any(getattr(item, "_closed", False) is True for item in (service, detail))):
                return False
            readers = (self.repository, search, getattr(service, "quest_projection_repository", None),
                       getattr(detail, "repository", None))
            for i, reader in enumerate(readers):
                if reader is None or any(reader is other for other in readers[:i]):
                    continue
                if reader is self.repository:
                    build = self.build_id
                elif reader is self.search_repository:
                    build = self.search_build
                else:
                    build = getattr(reader, "build_id", None)
                if not _reader_current(reader, build, None):
                    return False
            return True
        return (
            (self.search_repository is None or _reader_current(
                self.search_repository, self.search_build, self.publication.rag_sha256,
            ))
            and (self.repository is None or _reader_current(
                self.repository, self.build_id, self.publication.detail_sha256,
            ))
        )


def public_only_state(state: Any) -> bool:
    """A local HTTP connection cannot upgrade a public-only repository."""
    readers = (
        getattr(state, "search_service", None),
        getattr(state, "detail_projection_service", None),
        getattr(state, "catalog_service", None),
        getattr(getattr(state, "knowledge_facade", None), "search_service", None),
    )
    return any(getattr(getattr(service, "repository", None), "public_only", False) is True for service in readers)


def public_only_reader(app: FastAPI) -> bool:
    return public_only_state(app.state)


def install_entry_access(app: FastAPI, project_root: Path) -> None:
    try:
        spec = project_root / "config/rag/catalog-release.json"
        app.state.local_entry_pins = json.loads(spec.read_bytes())["player-v5"]
    except (OSError, ValueError, KeyError, TypeError):
        app.state.local_entry_pins = {}
    search = getattr(getattr(app.state, "search_service", None), "repository", None)
    detail = getattr(getattr(app.state, "detail_projection_service", None), "repository", None)
    if search is not None and detail is not None and getattr(app.state, "dataset_id", None) == "eldenring":
        app.state.repair_pair = LocalRepairPair(search, detail)


def _local_reader(request: Request) -> bool:
    if os.environ.get("ELDEN_RAG_PUBLIC_BASE_URL") or request.client is None:
        return False
    binding = getattr(request.app.state, "dataset_binding", None)
    if public_only_reader(request.app) or (
        binding is not None and binding.root is not request.app and public_only_reader(binding.root)
    ):
        return False
    if any(h in {"forwarded", "x-real-ip", "via", "x-forwarded", "x-original-forwarded-for",
                 "cf-connecting-ip", "true-client-ip", "x-client-ip"} or h.startswith("x-forwarded-")
           for h in request.headers):
        return False
    if request.headers.get("sec-fetch-site") not in {None, "same-origin", "none"}:
        return False
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.headers.get('host')}":
        return False
    try:
        return (
            ipaddress.ip_address(request.client.host).is_loopback
            and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
        )
    except ValueError:
        return False


def _entry_mount_current(app: FastAPI) -> bool:
    """An in-flight child request can outlive its registration in the root."""
    state = app.state
    binding = getattr(state, "dataset_binding", None)
    if binding is None or (binding.root is app and binding.publication is None):
        return True
    return (
        binding.app is app and binding.mounted() and state.catalog_service is binding.catalog
        and state.search_service.repository is binding.search_repository
        and state.detail_projection_service.repository is binding.repository
    )


def _approved_game(app: FastAPI, request: Request, *, dataset_id: str) -> bool:
    state = app.state
    pins = getattr(state, "local_entry_pins", None)
    if not pins or not _local_reader(request) or public_only_reader(app):
        return False
    dataset = getattr(state, "dataset_id", None)
    if dataset != dataset_id or dataset not in {"eldenring", "convergence", "the-hollow-throne"}:
        return False
    try:
        search, detail, catalog = state.search_service, state.detail_projection_service, state.catalog_service
        if (not search or not detail or not catalog or not _entry_mount_current(app)
                or state.detail_diagnostics.get("status") != "ready"
                or getattr(catalog, "_closed", False)
                or state.detail_diagnostics.get("build_id", catalog.build_id) != catalog.build_id
                or catalog.repository is not detail.repository or catalog.build_id != detail.repository.build_id):
            return False
        detail_manifest = detail.repository.manifest
        for layer, service, manifest in (
            ("rag", search, search.repository.manifest), ("detail", detail, detail_manifest),
        ):
            repo = service.repository
            if (service.profile is not Profile.LOCAL_FULL or service.serving_dataset_id != dataset
                    or getattr(repo, "_closed", False) or repo.public_only or repo.is_mod_guide
                    or not _verified_file(repo)
                    or not _active_manifest(manifest, repo.build_id)
                    or [repo.build_id, manifest["database_sha256"]] != pins[dataset][layer]):
                return False
            base = manifest.get("overlay_base")
            if dataset == "the-hollow-throne":
                if [base["build_id"], base["database_sha256"]] != pins["baseline"][layer]:
                    return False
            elif base is not None or getattr(repo, "_overlay_mode", False):
                return False
        baseline = detail_manifest["rag_baseline"]
        return [baseline["build_id"], baseline["database_sha256"]] == pins[dataset]["rag"]
    except (RepositoryVersionError, sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


@dataclass(frozen=True, slots=True)
class GameReaders:
    """Keep the actual readers alive and compare by identity across one permitted read."""

    dataset: str
    search: object
    detail: object
    catalog: object
    rag_reader: object
    detail_reader: object

    @classmethod
    def capture(cls, app: FastAPI) -> GameReaders:
        state = app.state
        search, detail = state.search_service, state.detail_projection_service
        return cls(state.dataset_id, search, detail, state.catalog_service, search.repository, detail.repository)

    def current(self, app: FastAPI, request: Request) -> bool:
        state = app.state
        return (
            _approved_game(app, request, dataset_id=self.dataset)
            and state.search_service is self.search and state.detail_projection_service is self.detail
            and state.catalog_service is self.catalog and state.search_service.repository is self.rag_reader
            and state.detail_projection_service.repository is self.detail_reader
        )


def _attach_armor_slot(detail: EntryDetail, catalog: CatalogService) -> EntryDetail:
    """Bind the displayed armor chapter to its own verified protector row."""
    eid = detail.entry.entity_id
    sections = [section for section in detail.sections if section.kind == "armor"]
    if (len(sections) != 1 or detail.profile != Profile.LOCAL_FULL.value or detail.build_id != catalog.build_id
            or detail.entry.availability not in ("available", "partial")):
        return detail
    section = sections[0]
    if (section.availability not in ("available", "partial") or section.data is None
            or section.context.game_version != "1.17.1"):
        return detail
    repo = catalog.repository
    try:
        if (not reviewed_armor_build(repo) or catalog.article_for_member(eid) != eid
                or catalog.member_ids.get(eid) != (eid,)):
            return detail
        record, = repo.detail_records_for_entity(eid, game_version="1.17.1", context="shared")
        if (record["build_id"] != detail.build_id or record["entity_id"] != eid or record["detail_kind"] != "armor"
                or record["game_version"] != section.context.game_version or record["context"] != "shared"
                or record["visibility"] != "local_only" or not _local_record(record)
                or repo.verified_database_identity != file_identity(repo.database_path)):
            return detail
        ref, = (r for r in record["source_refs"] if r.get("table") == "EquipParamProtector")
        if (not _local_record(ref) or ref["visibility"] != "local_only" or ref["source_id"] != "local_regulation"
                or ref["game_version"] != section.context.game_version or eid != "er:protector:" + ref["record_id"]
                or not ref["revision"] or not any(
                    s.source_id == ref["source_id"] and s.revision == ref["revision"]
                    and s.game_version == ref["game_version"] and s.kind != "opinion" for s in section.source_refs
                )):
            return detail
        slot = verified_armor_slot(record)
        if slot is None:
            return detail
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return detail
    data = section.data.model_copy(update={"armor_slot": slot})
    updated = section.model_copy(update={"data": data})
    return detail.model_copy(update={"sections": tuple(updated if s is section else s for s in detail.sections)})


def attach_local_reading(request: Request, query: EntryDetailRequest, detail: EntryDetail) -> EntryDetail:
    """Resolve local equipment fields and full-article links after matching the installed release."""
    eid, kind = detail.entry.entity_id, detail.entry.entity_type
    if kind != "location":
        if query.entity_id != eid or (query.include and not (kind == "armor" and "armor" in query.include)):
            return detail
        if kind != "class" and eid not in MECHANIC_LINK_IDS and kind not in STARTING_GEAR_TYPES:
            return detail
    if not _approved_game(request.app, request, dataset_id="eldenring"):
        return detail
    readers = GameReaders.capture(request.app)
    enriched = _local_reading(request, query, detail)
    return enriched if readers.current(request.app, request) else detail


def _local_reading(request: Request, query: EntryDetailRequest, detail: EntryDetail) -> EntryDetail:
    eid, kind = detail.entry.entity_id, detail.entry.entity_type
    state = request.app.state
    if kind == "armor":
        detail = _attach_armor_slot(detail, state.catalog_service)
        if query.include:
            return detail
    if kind == "location":
        return attach_place_variants(detail, state.catalog_service)
    if kind == "class":
        return attach_starting_gear_names(state, detail, requested_id=eid, local_access=True)
    if eid in MECHANIC_LINK_IDS:
        links = mechanic_links(state, detail.model_dump(mode="json"), requested_id=eid, local_access=True)
        return detail.model_copy(update={"mechanic_links": tuple(MechanicLink.model_validate(link) for link in links)})
    if is_starting_gear_candidate(state, eid):
        classes = starting_gear_links(state, detail.model_dump(mode="json"), requested_id=eid, local_access=True)
        return detail.model_copy(update={
            "starting_gear_links": tuple(StartingGearLink.model_validate(link) for link in classes),
        })
    return detail


@dataclass(frozen=True, slots=True)
class GuideReading:
    dataset: str
    digest: str
    items: Mapping[str, ModItem]
    catalog: CatalogService
    rag_build: str
    detail_build: str
    rag_sha256: str
    detail_sha256: str


def bind_guide_reading(app: FastAPI, digest: str) -> None:
    """Snapshot the frozen cards only after manifest, edition and source checks."""
    state = app.state
    rag = state.search_service.repository
    detail = state.detail_projection_service.repository
    state.guide_reading = GuideReading(
        state.dataset_id, digest, MappingProxyType(dict(state.mod_items)), state.catalog_service,
        rag.build_id, detail.build_id, rag.manifest["database_sha256"], detail.manifest["database_sha256"],
    )


def guide_mentions_available(app: FastAPI, request: Request) -> bool:
    state = app.state
    bound = getattr(state, "guide_reading", None)
    if not isinstance(bound, GuideReading) or not _local_reader(request) or public_only_reader(app):
        return False
    try:
        if (state.dataset_id != bound.dataset or not _entry_mount_current(app)
                or state.detail_diagnostics.get("status") != "ready"
                or state.detail_diagnostics.get("build_id", bound.detail_build) != bound.detail_build
                or state.catalog_service is not bound.catalog or bound.catalog._closed
                or bound.catalog.build_id != bound.detail_build
                or bound.catalog.repository is not state.detail_projection_service.repository
                or not bound.items or state.mod_items != bound.items):
            return False
        detail_manifest = bound.catalog.repository.manifest
        for service, manifest, build, sha in (
            (state.search_service, state.search_service.repository.manifest, bound.rag_build, bound.rag_sha256),
            (state.detail_projection_service, detail_manifest, bound.detail_build, bound.detail_sha256),
        ):
            repo = service.repository
            if (service.profile is not Profile.LOCAL_FULL or service.serving_dataset_id != bound.dataset
                    or repo.public_only or repo._closed or not repo.is_mod_guide
                    or repo.guide_dataset_id != bound.dataset or not _verified_file(repo)
                    or repo.build_id != build or not _active_manifest(manifest, build)
                    or manifest["database_sha256"] != sha):
                return False
        baseline = detail_manifest["rag_baseline"]
        return baseline["build_id"] == bound.rag_build and baseline["database_sha256"] == bound.rag_sha256
    except (RepositoryVersionError, sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def entry_capabilities(app: FastAPI | None, request: Request, *, dataset_id: str) -> dict[str, bool]:
    if app is None or not _approved_game(app, request, dataset_id=dataset_id):
        guide = (app is not None and dataset_id.endswith("-guide") and getattr(app.state, "dataset_id", None) == dataset_id
                 and guide_mentions_available(app, request))
        return {"entry_links": False, "weapon_matrix": False, "quest_rewards": False, "provided_items": False,
                "map_routes": False, "map_markers": False, "wiki_topics": False, "quest_places": False,
                **({"guide_mentions": True} if guide else {})}
    readers = GameReaders.capture(app)
    detail = app.state.detail_projection_service
    from .map_points import map_points_available
    routes = dataset_id == "eldenring" and vanilla_routes_available(detail.repository)

    def quests_enabled() -> bool:
        return (
            dataset_id == "eldenring" and getattr(app.state, "detail_enabled", False) is True
            and getattr(getattr(app.state, "ui_config", None), "quest_player_enabled", False) is True
            and getattr(readers.search, "quest_enabled", False) is True
            and getattr(detail, "quest_enabled", False) is True
        )

    quests = quests_enabled()
    rewards = quests and vanilla_rewards_available(detail.repository)
    capabilities = {
        "entry_links": True,
        "quest_rewards": rewards,
        "quest_places": quests and quests_enabled() and vanilla_quest_places_available(detail.repository),
        "wiki_topics": routes or rewards,
        "weapon_matrix": dataset_id == "eldenring" and vanilla_matrix_version(detail.repository) is not None,
        "map_routes": routes or (
            dataset_id in {"convergence", "the-hollow-throne"}
            and mod_pair_available(detail.repository, app.state.search_service.repository, dataset_id)
        ),
        "provided_items": (
            routes and vanilla_provided_items_available(detail.repository)
            and callable(getattr(getattr(app.state, "map_reader", None), "by_provider", None))
        ),
        "map_markers": routes and "regions" not in request.query_params and map_points_available(app),
    }
    if not readers.current(app, request):
        return dict.fromkeys(capabilities, False)
    if not quests_enabled():
        capabilities.update(quest_rewards=False, quest_places=False, wiki_topics=routes)
    return capabilities


def check_entry_read(request: Request, response: Response, entity_id: str | None = None) -> dict[str, bool]:
    response.headers["Cache-Control"] = "private, no-store"
    state = request.app.state
    if (state.detail_projection_service is None or state.catalog_service is None
            or state.detail_diagnostics.get("status") != "ready"):
        raise HTTPException(503, "词条资料暂不可用")
    if entity_id is not None and (
        not entity_id.strip() or entity_id.strip() != entity_id or len(entity_id) > 256 or not entity_id.isprintable()
    ):
        raise HTTPException(422, "无效的词条编号")
    return entry_capabilities(request.app, request, dataset_id=state.dataset_id)

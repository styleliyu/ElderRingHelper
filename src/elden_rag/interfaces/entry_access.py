"""Request-scoped access to installed game and guide editions."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import ipaddress
import json
import os
from pathlib import Path
import sqlite3
from types import MappingProxyType

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.catalog import CatalogService
from elden_rag.application.mechanic_links import MECHANIC_LINK_IDS, mechanic_links
from elden_rag.application.place_variants import attach_place_variants
from elden_rag.application.starting_gear import (
    STARTING_GEAR_TYPES, attach_starting_gear_names, is_starting_gear_candidate, starting_gear_links,
)
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest, MechanicLink, StartingGearLink
from elden_rag.domain.mod_items import ModItem
from elden_rag.storage.armor_slots import reviewed_armor_build, verified_armor_slot
from elden_rag.storage.local_repairs import LocalRepairPair
from elden_rag.storage.map_routes import _local_record, vanilla_routes_available
from elden_rag.storage.mod_map_routes import mod_pair_available
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.provided_items import vanilla_provided_items_available
from elden_rag.storage.quest_places import vanilla_quest_places_available
from elden_rag.storage.quest_rewards import vanilla_rewards_available
from elden_rag.storage.weapon_matrix import vanilla_matrix_version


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


def _approved_game(app: FastAPI, request: Request, *, dataset_id: str) -> bool:
    state = app.state
    pins = getattr(state, "local_entry_pins", None)
    if not pins or not _local_reader(request):
        return False
    dataset = getattr(state, "dataset_id", None)
    if dataset != dataset_id or dataset not in {"eldenring", "convergence", "the-hollow-throne"}:
        return False
    try:
        search, detail, catalog = state.search_service, state.detail_projection_service, state.catalog_service
        if (not search or not detail or not catalog or state.detail_diagnostics.get("status") != "ready"
                or catalog.repository is not detail.repository or catalog.build_id != detail.repository.build_id):
            return False
        for layer, service in (("rag", search), ("detail", detail)):
            repo = service.repository
            if (service.profile is not Profile.LOCAL_FULL or service.serving_dataset_id != dataset
                    or repo.public_only or repo.is_mod_guide or repo.verified_database_identity is None
                    or [repo.build_id, repo.manifest["database_sha256"]] != pins[dataset][layer]):
                return False
            base = repo.manifest.get("overlay_base")
            if dataset == "the-hollow-throne":
                if [base["build_id"], base["database_sha256"]] != pins["baseline"][layer]:
                    return False
            elif base is not None:
                return False
        baseline = detail.repository.manifest["rag_baseline"]
        return [baseline["build_id"], baseline["database_sha256"]] == pins[dataset]["rag"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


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
    if not isinstance(bound, GuideReading) or not _local_reader(request):
        return False
    try:
        if (state.dataset_id != bound.dataset or state.detail_diagnostics.get("status") != "ready"
                or state.catalog_service is not bound.catalog or bound.catalog._closed
                or bound.catalog.build_id != bound.detail_build
                or bound.catalog.repository is not state.detail_projection_service.repository
                or not bound.items or state.mod_items != bound.items):
            return False
        for service, build, sha in (
            (state.search_service, bound.rag_build, bound.rag_sha256),
            (state.detail_projection_service, bound.detail_build, bound.detail_sha256),
        ):
            repo = service.repository
            if (service.profile is not Profile.LOCAL_FULL or service.serving_dataset_id != bound.dataset
                    or repo.public_only or repo._closed or not repo.is_mod_guide
                    or repo.guide_dataset_id != bound.dataset or repo.verified_database_identity is None
                    or repo.build_id != build or repo.manifest["database_sha256"] != sha):
                return False
        baseline = bound.catalog.repository.manifest["rag_baseline"]
        return baseline["build_id"] == bound.rag_build and baseline["database_sha256"] == bound.rag_sha256
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def entry_capabilities(app: FastAPI | None, request: Request, *, dataset_id: str) -> dict[str, bool]:
    if app is None or not _approved_game(app, request, dataset_id=dataset_id):
        guide = (app is not None and dataset_id.endswith("-guide") and getattr(app.state, "dataset_id", None) == dataset_id
                 and guide_mentions_available(app, request))
        return {"entry_links": False, "weapon_matrix": False, "quest_rewards": False, "provided_items": False,
                "map_routes": False, "map_markers": False, "wiki_topics": False, "quest_places": False,
                **({"guide_mentions": True} if guide else {})}
    detail = app.state.detail_projection_service
    from .map_points import map_points_available
    routes = dataset_id == "eldenring" and vanilla_routes_available(detail.repository)
    quest_enabled = (
        dataset_id == "eldenring" and getattr(app.state, "detail_enabled", False) is True
        and getattr(getattr(app.state, "ui_config", None), "quest_player_enabled", False) is True
        and getattr(app.state.search_service, "quest_enabled", False) is True
        and getattr(detail, "quest_enabled", False) is True
    )
    rewards = quest_enabled and vanilla_rewards_available(detail.repository)
    return {
        "entry_links": True,
        "quest_rewards": rewards,
        "quest_places": quest_enabled and vanilla_quest_places_available(detail.repository),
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

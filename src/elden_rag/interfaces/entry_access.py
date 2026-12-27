"""Request-scoped access to local, pinned game-entry projections."""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.config import Profile
from elden_rag.storage.local_repairs import LocalRepairPair
from elden_rag.storage.map_routes import vanilla_routes_available
from elden_rag.storage.mod_map_routes import mod_pair_available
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


def entry_capabilities(app: FastAPI | None, request: Request, *, dataset_id: str) -> dict[str, bool]:
    if app is None or not _approved_game(app, request, dataset_id=dataset_id):
        return {"entry_links": False, "weapon_matrix": False, "quest_rewards": False, "provided_items": False,
                "map_routes": False, "map_markers": False, "wiki_topics": False, "quest_places": False}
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

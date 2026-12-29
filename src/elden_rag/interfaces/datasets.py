"""Explicit dataset applications with independent services and session stores."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import replace
from functools import cache
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from types import MappingProxyType
from typing import Any

from fastapi import FastAPI, Request, Response

from elden_rag.application.guide_outfits import guide_outfits
from elden_rag.application.guide_smithing import smithing_guide
from elden_rag.application.guide_topics import guide_topics
from elden_rag.application.merchant_ingredients import merchant_ingredients
from elden_rag.application.mod_fact_lookup import ModFactLookup
from elden_rag.application.mod_item_regions import reviewed_region
from elden_rag.application.mod_item_traits import mod_item_traits
from elden_rag.application.search_service import SearchService
from elden_rag.application.visual_search_service import IconSearchService
from elden_rag.config import load_config
from elden_rag.domain.dataset import Publication
from elden_rag.domain.mod_items import GuideOutfit, GuideSmithing, ModReplacement, ModRoute
from elden_rag.interfaces.catalog_counts import public_catalog_counts
from elden_rag.interfaces.comparison_routes import install_comparisons
from elden_rag.interfaces.entry_access import bind_guide_reading, entry_capabilities
from elden_rag.interfaces.catalog_routes import batch_icon_build
from elden_rag.interfaces.public_read import GAME_DATASETS, is_release_state, names_only, public_read, show_media
from elden_rag.interfaces.visual_setup import release_visual_services
from elden_rag.retrieval.embedding import EmbeddingError
from elden_rag.storage.mod_items import check_mod_sources, read_mod_items
from elden_rag.storage.overlay import OverlayBaselineError, OverlayMountContext
from elden_rag.storage.repository import RepositoryVersionError
from elden_rag.storage.vector_store import VectorStoreError, VectorStoreIntegrityError


def _mounted_media(app: FastAPI) -> dict[str, bool]:
    icons = getattr(app.state, "icon_search", None)
    return {
        "visual_search": getattr(app.state, "visual_search", None) is not None,
        "similar_icons": icons is not None,
        "icon_search": icons is not None and icons.matcher is not None,
    }


def _dataset_capabilities(app: FastAPI) -> dict[str, Any]:
    search = getattr(app.state, "search_service", None)
    scope_cap = getattr(app.state, "scope_capability", None)
    caps: dict[str, Any] = {
        "hybrid": bool(search is not None and getattr(search, "vector_retriever", None) is not None),
        "catalog": getattr(app.state, "catalog_service", None) is not None,
        "detail": bool(getattr(app.state, "detail_enabled", False) or getattr(app.state, "detail_projection_service", None) is not None),
    }
    caps.update({name: True for name, enabled in _mounted_media(app).items() if enabled})
    if scope_cap is not None and hasattr(scope_cap, "to_dict"):
        caps["content_scope"] = scope_cap.to_dict()
    return caps


def _picker_choice(choice: dict[str, Any], app: FastAPI) -> dict[str, Any]:
    catalog = getattr(app.state, "catalog_service", None)
    if catalog is None:
        return choice
    try:
        summary = catalog.summary()
    except (ValueError, OSError, sqlite3.Error, RepositoryVersionError) as exc:
        logging.getLogger(__name__).warning(
            "Catalog summary unavailable for %s (%s)", choice["id"], type(exc).__name__,
        )
        return choice
    if choice["id"] == "eldenring":
        facets = {k: v for k, v in summary["facets"].items() if k != "mod_diff"}
        summary = {**summary, "facets": facets, "mod_diff_applicable": False}
    return {**choice, "catalog_summary": summary}


def _request_choice(
    row: dict[str, Any], app: FastAPI | None, request: Request, *, public: bool, picker: bool,
) -> dict[str, Any]:
    # Both cached lists can share the same capability and summary objects.
    key = row["id"]
    caps = dict(row["capabilities"])
    choice = {**row, "capabilities": caps}
    if picker:
        caps.update(entry_capabilities(app, request, dataset_id=key))
    if not public:
        if (picker and app is not None and caps.get("catalog") and caps.get("detail")
                and (caps.get("entry_links") or caps.get("guide_mentions"))
                and getattr(app.state, "mod_replacements", None)):
            caps["mod_replacements"] = True
        if picker and app is not None and caps.get("icon_search") is True:
            if build := batch_icon_build(app, key, caps):
                caps["batch_icon_build"] = build
        return choice
    caps.pop("guide_mentions", None)
    if picker and key == "eldenring" and row["available"] and app is not None:
        from .wiki_topics import reading_collections_available

        if reading_collections_available(app):
            caps["reading_collections"] = True
    catalog = getattr(app.state, "catalog_service", None) if app is not None else None
    restricted = names_only(catalog, key)
    if not restricted and show_media(key, public=True):
        if (key in GAME_DATASETS and "catalog_summary" in row
                and (app is None or not is_release_state(app.state))):
            summary = row["catalog_summary"]
            choice["catalog_summary"] = {
                **summary,
                "facets": {field: options for field, options in summary.get("facets", {}).items()
                           if field not in {"weapon_types", "armor_slots", "effects", "subcategories"}},
                "numeric_fields": {}, "category_labels": {},
            }
        if "indexed_icon_sources" in caps:
            caps["indexed_icon_sources"] = [
                source for source in caps["indexed_icon_sources"] if show_media(source, public=True)
            ]
        return choice

    for name in ("visual_search", "similar_icons", "icon_search", "indexed_icon_sources"):
        caps.pop(name, None)
    if restricted:
        caps.update(catalog_names_only=True, hybrid=False)
        choice.pop("mod_collection", None)
        if "catalog_summary" in row:
            choice["catalog_summary"] = public_catalog_counts(row["catalog_summary"])
    else:
        for field in ("catalog_summary", "mod_collection"):
            if field in row:
                choice[field] = {**row[field], "illustrated": 0}
    if app is not None and row["available"] and key.endswith("-guide"):
        choice["media_policy"] = {"mode": "guide_text_only_v1", "mounted": _mounted_media(app)}
    return choice


def _publication(app: FastAPI, key: str, publication: Publication) -> dict[str, Any]:
    search = app.state.search_service
    detail = app.state.detail_projection_service
    if (publication.identity.dataset != key or not search or not detail
            or search.repository.manifest["database_sha256"] != publication.rag_sha256
            or detail.repository.manifest["database_sha256"] != publication.detail_sha256):
        raise ValueError("publication does not match mounted databases")
    return dict(label_en=publication.label_en, release=publication.identity.model_dump(),
                scope=publication.scope, languages=publication.languages,
                baseline=publication.baseline.model_dump() if publication.baseline else None,
                capabilities={**_dataset_capabilities(app), "detail": True})


def _location(parent: Path, entry: dict[str, Any], field: str) -> Path:
    if not isinstance(entry.get(field), str) or not entry[field].strip():
        raise ValueError("missing dataset resource path")
    return (parent / entry[field]).resolve()


def _check_roots(
    app: FastAPI, config: dict[str, Any], parent: Path, optional: frozenset[str],
) -> set[str]:
    missing: set[str] = set()
    indexes = [s.repository.manifest_path.parent for s in
               (app.state.search_service, app.state.detail_projection_service)]
    feedback = [app.state.feedback_directory]
    data = []
    for entry in config["datasets"]:
        try:
            rag, detail, store, inputs = (
                _location(parent, entry, key) for key in ("rag_root", "detail_root", "feedback_root", "data_root")
            )
        except (ValueError, OSError):
            if entry["id"] not in optional:
                raise
            missing.add(entry["id"])
            continue
        indexes.extend((rag, detail))
        feedback.append(store)
        data.append(inputs)
    paths = feedback + indexes
    for i, path in enumerate(paths):
        for other in paths[i + 1:] + (data if i < len(feedback) else []):
            if path.is_relative_to(other) or other.is_relative_to(path):
                raise ValueError("overlapping dataset storage")
    return missing


def _shared_encoder(service: Any, runtime_path: Path) -> Any | None:
    """Reuse only the same verified model; corpus and query caches stay separate."""
    from elden_rag.retrieval.embedding import OnnxEmbeddingAdapter

    adapter = getattr(getattr(service, "vector_retriever", None), "adapter", None)
    if not isinstance(adapter, OnnxEmbeddingAdapter):
        return None
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    expected = {
        "runtime_version": adapter.runtime_binding["runtime_version"],
        "model_id": adapter.candidate.model_id,
        "revision": adapter.candidate.revision,
        "precision": adapter.protocol.dtype,
        "pooling": "cls",
        "normalization": "l2",
        "model_sha256": adapter.runtime_binding["model_sha256"],
        "tokenizer_sha256": adapter.runtime_binding["tokenizer_sha256"],
    }
    if any(runtime.get(key) != value for key, value in expected.items()):
        return None
    # Keep the selected dataset's own runtime files under the same integrity
    # contract even though inference can use the already loaded session.
    for key, digest in (("model_file", "model_sha256"), ("tokenizer_file", "tokenizer_sha256")):
        adapter.verify_cached_file((runtime_path.parent / runtime[key]).resolve(), runtime[digest], name=key)
    return adapter


def _register_baseline(app: FastAPI, mount_ctx: OverlayMountContext) -> None:
    main_service = app.state.search_service
    if main_service is not None:
        main_repo = getattr(main_service, "repository", None)
        if main_repo is not None:
            main_db = getattr(main_repo, "database_path", None)
            main_sha = (getattr(main_repo, "manifest", None) or {}).get("database_sha256")
            if main_db is not None and main_sha:
                mount_ctx.register_verified_file(
                    Path(main_db), str(main_sha), getattr(main_repo, "verified_database_identity", None)
                )
        main_vec_store = getattr(getattr(main_service, "vector_retriever", None), "store", None)
        if main_vec_store is not None:
            mount_ctx.register_vector_store(main_vec_store)
        main_retrievers = main_service.__dict__.get("retrievers")
        if isinstance(main_retrievers, dict) and "structured" in main_retrievers:
            mount_ctx.register_structured_retriever(main_retrievers["structured"])
    main_detail_service = getattr(app.state, "detail_projection_service", None)
    if main_detail_service is not None:
        main_detail_repo = getattr(main_detail_service, "repository", None)
        if main_detail_repo is not None:
            main_detail_db = getattr(main_detail_repo, "database_path", None)
            main_detail_sha = (getattr(main_detail_repo, "manifest", None) or {}).get("database_sha256")
            if main_detail_db is not None and main_detail_sha:
                mount_ctx.register_verified_file(
                    Path(main_detail_db), str(main_detail_sha), getattr(main_detail_repo, "verified_database_identity", None)
                )


def _open_child(app: FastAPI, entry: dict[str, Any], config_path: Path,
                publication: Publication | None, is_overlay_entry: bool, mount_ctx: OverlayMountContext,
                create_child: Callable[..., FastAPI] | None) -> tuple[FastAPI, dict[str, Any]]:
    key = entry["id"]
    if not isinstance(entry.get("label"), str) or not entry["label"].strip():
        raise ValueError("missing dataset label")
    guide = publication is not None and publication.scope == "excerpt" and key.endswith("-guide")
    collection = "mod_items_manifest" in entry or "mod_items_sha256" in entry
    if guide and (entry.get("image_mapping_manifest") or (entry.get("images_root") and not collection)):
        raise ValueError("guide images require their own reviewed item manifest")

    def location(field: str) -> Path:
        return _location(config_path.parent, entry, field)
    runtime_path, project = location("config_path"), location("project_root")
    rag, detail, data = location("rag_root"), location("detail_root"), location("data_root")
    if not data.is_dir() or rag == detail:
        raise ValueError("dataset inputs and distinct index roots are required")
    feedback = location("feedback_root")
    if any(feedback.is_relative_to(root) or root.is_relative_to(feedback) for root in (rag, detail, data)):
        raise ValueError("dataset feedback must remain outside knowledge assets")
    runtime = load_config(runtime_path)
    encoder = _shared_encoder(app.state.search_service, location("runtime_manifest_path"))
    if create_child is None:
        raise ValueError("a dataset application factory is required")
    with ExitStack() as resources:
        service = SearchService.open(output_root=rag, config_path=runtime_path, project_root=project,
            data_root=data, detail_output_root=detail,
            hybrid_config_path=location("hybrid_config_path"),
            vector_manifest_path=location("vector_manifest_path"),
            runtime_manifest_path=location("runtime_manifest_path"), embedding_adapter=encoder,
            mount_context=mount_ctx)
        resources.callback(service.close)
        if entry.get("rag_build_id") != service.repository.build_id:
            raise ValueError("dataset RAG build does not match registration")
        # Reject a foreign corpus even when two datasets reuse entity IDs.
        if service.repository.has_foreign_chunk_sources(key):
            raise ValueError("dataset source ownership mismatch")
        base_image_store = getattr(app.state, "entry_images", None)
        source_image_stores = {"eldenring": base_image_store} if base_image_store is not None else None
        child = create_child(service, output_root=rag, config_path=runtime_path, project_root=project,
            detail_output_root=detail, dataset_id=key, ui_enabled=False, ui_default_entry=False,
            feedback_config=replace(runtime.feedback, directory=str(feedback)),
            entry_images_root=location("images_root") if entry.get("images_root") else None,
            entry_image_mapping_path=location("image_mapping_manifest") if entry.get("image_mapping_manifest") else None,
            source_image_stores=None if guide else source_image_stores,
            visual_encoders=app.state.visual_encoders,
            mount_context=mount_ctx)
        for resource in (child.state.detail_projection_service, child.state.catalog_service):
            if resource is not None:
                resources.callback(resource.close)
        if child.state.detail_diagnostics.get("build_id") != entry.get("detail_build_id") or child.state.detail_diagnostics.get("status") != "ready":
            detail_err = str(child.state.detail_diagnostics.get("detail") or "")
            if is_overlay_entry and (
                child.state.detail_diagnostics.get("overlay_baseline_error")
                or "overlay base" in detail_err.lower()
            ):
                raise OverlayBaselineError(detail_err or "dataset detail overlay baseline mismatch")
            raise ValueError("dataset detail build does not match registration")
        # The image store may also discover a mapping beside the library manifest.
        images = getattr(child.state, "entry_images", None)
        mapping = images.mapping_meta if images else None
        if entry.get("image_mapping_manifest") or mapping is not None:
            if not mapping or entry["detail_build_id"] not in images.mapping_build_ids:
                raise ValueError("registered image mapping does not match detail build")
            if publication and mapping["target_release"] != publication.identity.release:
                raise ValueError("registered image mapping does not match dataset release")
        projection = child.state.detail_projection_service
        baseline = projection.repository.manifest.get("rag_baseline", {}) if projection is not None else {}
        if baseline.get("build_id") != service.repository.build_id or baseline.get("database_sha256") != service.repository.manifest["database_sha256"]:
            raise ValueError("dataset detail/RAG source binding mismatch")
        if entry.get("require_hybrid", True) and service.vector_retriever is None:
            if is_overlay_entry:
                raise OverlayBaselineError("overlay dataset vector baseline failed verification")
            raise ValueError("registered dataset requires its bound vector runtime")
        metadata = _publication(child, key, publication) if publication else {}
        if guide:
            child.state.guide_label = entry["label"]
        if collection:
            catalog = child.state.catalog_service
            if (not guide or publication is None or publication.baseline is not None
                    or entry.get("version") != publication.identity.release or catalog is None
                    or not service.repository.is_mod_guide):
                raise ValueError("mod items require an independent guide catalog")
            items = read_mod_items(
                location("mod_items_manifest"), digest=entry["mod_items_sha256"],
                dataset=key, edition=publication.identity.release, rag_build=entry["rag_build_id"],
                detail_build=entry["detail_build_id"], article_ids=catalog.article_names,
                images=child.state.entry_images,
            )
            check_mod_sources(items, publication.identity, projection.repository)
            acquisitions = {eid: item.acquisition_types for eid, item in items.items() if item.acquisition_types}
            if acquisitions:
                regions: dict[str, dict[str, str]] = {}
                for eid in acquisitions:
                    for route in items[eid].acquisition_evidence:
                        region = reviewed_region(key, route.method, route.evidence_zh, route.evidence_en)
                        if region:
                            regions.setdefault(eid, {})[route.method] = region
                catalog.bind_guide_acquisitions(acquisitions, regions=regions)
                child.state.mod_routes = {
                    eid: tuple(ModRoute(method=method, region=region) for method, region in pairs.items())
                    for eid, pairs in regions.items()
                }
            traits = {eid: mod_item_traits(eid, item) for eid, item in items.items()}
            catalog.bind_guide_traits(traits)
            if catalog.uses_guide_traits and any(catalog.numeric_fields.values()):
                service.guide_numeric_filter = catalog.eligible_guide_numbers
            child.state.mod_stats = {eid: trait.numbers for eid, trait in traits.items() if trait.numbers}
            child.state.mod_items = items
            bind_guide_reading(child, entry["mod_items_sha256"])
            topics = {eid: guide_topics(key, eid, item) for eid, item in items.items()}
            guide_prices = None
            if schedule := smithing_guide(key, items):
                guide_prices = GuideSmithing.model_validate(schedule)
                topics[guide_prices.guide_id] |= {"smithing_budget"}
                linked = {guide_prices.guide_id, "er:npc:reforged-guide-smithing-master-hewg"}
                linked.update(tier.entity_id for tier in guide_prices.tiers)
                child.state.guide_smithing = dict.fromkeys(linked.intersection(items), guide_prices)
            links = catalog.repository.guide_links()
            outfits = guide_outfits(key, items, catalog.article_names, catalog.article_names_en, links)
            for eid, data in outfits.items():
                if eid in child.state.guide_outfits:
                    continue
                outfit = GuideOutfit.model_validate(data)
                for member in outfit.members:
                    topics[member.entity_id] |= {"armor_set"}
                    child.state.guide_outfits[member.entity_id] = outfit
            catalog.bind_guide_topics(topics)
            shops = [eid for eid, tags in topics.items() if "shop_stock" in tags]
            ingredient_offers = []
            if shops and key == "reforged-guide":
                ingredient_offers = merchant_ingredients(key, items, catalog.article_names, catalog.article_names_en, links)
                child.state.merchant_stock = {
                    "dataset_id": key, "build_id": entry["detail_build_id"], "search_build_id": entry["rag_build_id"],
                    "shops": [{
                        "status": "found",
                        "entry": {"entity_type": "npc", "entity_id": eid,
                                  "name_zh": catalog.article_names[eid], "name_en": catalog.article_names_en.get(eid)},
                        "mod_item": items[eid].model_dump(mode="json", include={"facts", "sources"}),
                    } for eid in shops],
                }
                if ingredient_offers:
                    child.state.merchant_stock["ingredient_offers"] = ingredient_offers
            service.mod_fact_lookup = ModFactLookup(
                dataset=key, items=items, names=catalog.article_names, english=catalog.article_names_en,
                links=links, smithing=guide_prices,
                aliases={
                    eid: tuple(row["alias"] for row in service.repository.aliases_for_entity(eid))
                    for eid in items if key == "clever-guide" or eid.startswith(("er:weapon:", "er:shield:"))
                },
            )
            metadata["mod_collection"] = {
                "items": len(items),
                "illustrated": sum(bool(item.image_url) for item in items.values()),
                "with_facts": sum(bool(item.facts) for item in items.values()),
                "with_acquisition": len(acquisitions),
                "with_stats": len(child.state.mod_stats),
            }
            if ingredient_offers:
                metadata["mod_collection"]["shop_ingredients"] = [offer["entity_id"] for offer in ingredient_offers]
        child.state.dataset_owns_service = True
        resources.pop_all()
        return child, metadata


def _check_ids(entries: list[dict[str, Any]]) -> None:
    seen = {"eldenring"}
    for entry in entries:
        key = entry.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", key) or key in seen:
            raise ValueError("invalid or duplicate dataset registration")
        seen.add(key)


def _close_child(child: FastAPI) -> None:
    release_visual_services(child)
    for resource in (child.state.catalog_service, child.state.detail_projection_service, child.state.search_service):
        if resource is not None:
            resource.close()


def _bind_indexed_icons(app: FastAPI, choices: list[dict[str, Any]]) -> None:
    """Share only verified, visible M2 references within this mounted application."""
    mounted = {"eldenring": app, **app.state.dataset_apps}
    indices = {}
    for choice in choices:
        key = choice["id"]
        if not choice["available"] or key not in mounted:
            continue
        state = mounted[key].state
        icons = getattr(state, "icon_search", None)
        catalog = getattr(state, "catalog_service", None)
        if not isinstance(icons, IconSearchService) or catalog is None:
            continue
        build = icons.manifest.build
        if (build.dataset_id != key or build.detail_build_id != catalog.build_id
                or icons.visual.images is not state.entry_images or icons.visual.store.manifest.build != build):
            continue
        visible = catalog.article_names.keys()
        if any(row.entity_id in visible for row in icons.visual.store.entries):
            indices[key] = (icons, visible)
    for choice in choices:
        key = choice["id"]
        if key not in indices:
            continue
        target = indices[key][0]
        compatible = {name: pair for name, pair in indices.items() if target.compatible_with(pair[0])}
        mounted[key].state.indexed_icon_sources = MappingProxyType(compatible)
        choice["capabilities"]["indexed_icon_sources"] = list(compatible)


def _bind_replacements(app: FastAPI) -> None:
    """Join only mounted, versioned catalogs. A replacement never supplies the other item's stats or art."""
    base = getattr(app.state, "catalog_service", None)
    if base is None or "eldenring" not in app.state.dataset_publications:
        return
    reverse: dict[str, list[ModReplacement]] = {}
    for key, child in app.state.dataset_apps.items():
        items = getattr(child.state, "mod_items", None)
        publication = app.state.dataset_publications.get(key)
        if not items or not publication:
            continue
        edition = publication.identity.release
        guide = child.state.catalog_service
        links = {}
        for eid, original in base.replacements_for(key, items).items():
            zh, en = guide.article_names.get(eid), guide.article_names_en.get(eid)
            if not zh or not en:
                continue
            links[eid] = (ModReplacement(
                dataset="eldenring", entity_id=original, name=base.article_names[original],
                name_en=base.article_names_en[original], direction="replaces", version=edition,
            ),)
            reverse.setdefault(original, []).append(ModReplacement(
                dataset=key, entity_id=eid, name=zh, name_en=en, direction="replaced_by", version=edition,
            ))
        child.state.mod_replacements = links
    app.state.mod_replacements = {key: tuple(links) for key, links in reverse.items()}


def install_datasets(app: FastAPI, path: Path | str | None, *,
                     create_child: Callable[..., FastAPI] | None = None,
                     optional: frozenset[str] = frozenset()) -> None:
    app.state.dataset_publications = {}
    app.state.dataset_apps = {}
    app.state.dataset_mount_errors = {}
    choices: list[dict[str, Any]] = [{
        "id": "eldenring",
        "label": "游戏原版",
        "api_prefix": "",
        "available": app.state.search_service is not None,
        "capabilities": _dataset_capabilities(app),
    }]
    registered = list(choices)
    if path is not None:
        config_path = Path(path).resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config.get("schema_version") not in (1, 2) or not isinstance(config.get("datasets"), list):
            raise ValueError("dataset registry must use schema_version 1 or 2 and datasets")
        _check_ids(config["datasets"])
        if optional and (config["schema_version"] != 2 or "eldenring" in optional):
            raise ValueError("optional datasets require a versioned registry and cannot include the base")
        base = None
        missing_roots: set[str] = set()
        if config["schema_version"] == 2:
            base = Publication.model_validate(config["base"])
            choices[0].update(_publication(app, "eldenring", base))
            missing_roots = _check_roots(app, config, config_path.parent, optional)
            app.state.dataset_publications["eldenring"] = base
        with ExitStack() as mounted, OverlayMountContext() as mount_ctx:
            _register_baseline(app, mount_ctx)
            for entry in config["datasets"]:
                key = entry["id"]
                overlay = False
                publication = None
                try:
                    publication = Publication.model_validate(entry["publication"]) if base else None
                    if key in missing_roots:
                        raise ValueError("missing dataset storage roots")
                    overlay = bool((publication and publication.scope == "overlay") or entry.get("overlay_isolated"))
                    if publication and publication.baseline and publication.baseline != base.identity:
                        if overlay and entry.get("isolate_overlay_failure"):
                            raise OverlayBaselineError("registered baseline does not match base release")
                        raise ValueError("registered baseline does not match base release")
                    child, metadata = _open_child(app, entry, config_path, publication, overlay, mount_ctx, create_child)
                except (ValueError, OSError, KeyError, sqlite3.Error, RepositoryVersionError, VectorStoreError,
                        EmbeddingError) as exc:
                    if overlay and isinstance(exc, (OverlayBaselineError, VectorStoreIntegrityError)):
                        app.state.dataset_mount_errors[key] = str(exc)
                    elif key in optional:
                        app.state.dataset_mount_errors[key] = f"optional dataset unavailable ({type(exc).__name__})"
                    else:
                        raise
                    # Keep the default discovery contract mounted-only. The picker
                    # can request unavailable registrations without operator errors.
                    label = entry.get("label")
                    unavailable = {
                        "id": key, "label": label if isinstance(label, str) and label.strip() else key,
                        "api_prefix": f"/datasets/{key}",
                        "available": False, "capabilities": {"hybrid": False, "catalog": False, "detail": False},
                    }
                    if publication and publication.identity.dataset == key:
                        unavailable.update(label_en=publication.label_en, scope=publication.scope,
                                           release=publication.identity.model_dump(), version=publication.identity.release)
                    registered.append(unavailable)
                    continue
                mounted.callback(_close_child, child)
                app.state.dataset_apps[key] = child
                if publication:
                    app.state.dataset_publications[key] = publication
                prefix = f"/datasets/{key}"
                app.mount(prefix, child, name=f"dataset-{key}")
                choices.append({
                    "id": key, "label": entry["label"], "version": entry.get("version"),
                    "api_prefix": prefix, "available": True, "capabilities": _dataset_capabilities(child),
                    **metadata,
                })
                registered.append(choices[-1])
            _bind_replacements(app)
            install_comparisons(app, choices, os.environ.get("ELDEN_RAG_COMPARISON_ROOT"),
                                os.environ.get("ELDEN_RAG_COMPARISON_SHA256"))
            mounted.pop_all()

    _bind_indexed_icons(app, choices)

    @cache
    def child_choices() -> list[dict[str, Any]]:
        mounted = app.state.dataset_apps
        return [
            _picker_choice(row, mounted[row["id"]])
            if row["available"] and row["id"] in mounted else row
            for row in registered[1:]
        ]

    def dataset_choices(include_unavailable: bool) -> list[dict[str, Any]]:
        if not include_unavailable:
            return choices
        # Only the base game's filter totals depend on the request's evidence scope.
        base = registered[0]
        return [_picker_choice(base, app) if base["available"] else base, *child_choices()]

    # FastAPI can retain endpoint functions beyond the app's lifespan.
    app.state.dataset_choices = dataset_choices

    @app.get("/v1/datasets")
    def datasets(request: Request, response: Response, include_unavailable: bool = False) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        public = public_read(request)
        apps = {"eldenring": request.app, **request.app.state.dataset_apps}
        rows = [
            _request_choice(
                row, apps.get(row["id"]) if row["available"] else None, request,
                public=public, picker=include_unavailable,
            )
            for row in request.app.state.dataset_choices(include_unavailable)
        ]
        return {"default": "eldenring", "datasets": rows}

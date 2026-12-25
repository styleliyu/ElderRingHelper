"""Explicit dataset applications with independent services and session stores."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re
from typing import Any

from fastapi import FastAPI

from elden_rag.domain.dataset import Publication


def _dataset_capabilities(app: FastAPI) -> dict[str, Any]:
    search = getattr(app.state, "search_service", None)
    scope_cap = getattr(app.state, "scope_capability", None)
    caps: dict[str, Any] = {
        "hybrid": bool(search is not None and getattr(search, "vector_retriever", None) is not None),
        "catalog": getattr(app.state, "catalog_service", None) is not None,
        "detail": bool(getattr(app.state, "detail_enabled", False) or getattr(app.state, "detail_projection_service", None) is not None),
    }
    if getattr(app.state, "visual_search", None) is not None:
        caps["visual_search"] = True
    icons = getattr(app.state, "icon_search", None)
    if icons is not None:
        caps["similar_icons"] = True
        if icons.encoder_root is not None:
            caps["icon_search"] = True
    if scope_cap is not None and hasattr(scope_cap, "to_dict"):
        caps["content_scope"] = scope_cap.to_dict()
    return caps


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


def _check_roots(app: FastAPI, config: dict[str, Any], parent: Path) -> None:
    indexes = [s.repository.manifest_path.parent for s in
               (app.state.search_service, app.state.detail_projection_service)]
    feedback = [app.state.feedback_directory]
    data = []
    for entry in config["datasets"]:
        indexes.extend((parent / entry[k]).resolve() for k in ("rag_root", "detail_root"))
        feedback.append((parent / entry["feedback_root"]).resolve())
        data.append((parent / entry["data_root"]).resolve())
    paths = feedback + indexes
    for i, path in enumerate(paths):
        for other in paths[i + 1:] + (data if i < len(feedback) else []):
            if path.is_relative_to(other) or other.is_relative_to(path):
                raise ValueError("overlapping dataset storage")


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


def install_datasets(app: FastAPI, path: Path | str | None) -> None:
    from elden_rag.application.search_service import SearchService
    from elden_rag.config import load_config
    from elden_rag.interfaces.api import create_app

    app.state.dataset_apps = {}
    app.state.dataset_mount_errors = {}
    choices: list[dict[str, Any]] = [{
        "id": "eldenring",
        "label": "游戏原版",
        "api_prefix": "",
        "available": app.state.search_service is not None,
        "capabilities": _dataset_capabilities(app),
    }]
    if path is not None:
        config_path = Path(path).resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config.get("schema_version") not in (1, 2) or not isinstance(config.get("datasets"), list):
            raise ValueError("dataset registry must use schema_version 1 or 2 and datasets")
        base = None
        if config["schema_version"] == 2:
            base = Publication.model_validate(config["base"])
            choices[0].update(_publication(app, "eldenring", base))
            _check_roots(app, config, config_path.parent)
        try:
            from elden_rag.storage.overlay import OverlayBaselineError, OverlayMountContext
            from elden_rag.storage.vector_store import VectorStoreIntegrityError

            with OverlayMountContext() as mount_ctx:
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

                for entry in config["datasets"]:
                    key = entry["id"]
                    if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", key) or key == "eldenring" or key in app.state.dataset_apps:
                        raise ValueError("invalid or duplicate dataset registration")
                    publication = Publication.model_validate(entry["publication"]) if base else None
                    is_overlay_entry = bool(
                        (publication and publication.scope == "overlay")
                        or entry.get("overlay_isolated", False)
                    )
                    if publication and publication.baseline and publication.baseline != base.identity:
                        if is_overlay_entry and entry.get("isolate_overlay_failure", False):
                            app.state.dataset_mount_errors[key] = "registered baseline does not match base release"
                            continue
                        raise ValueError("registered baseline does not match base release")
                    def location(field: str) -> Path:
                        return (config_path.parent / entry[field]).resolve()
                    runtime_path, project = location("config_path"), location("project_root")
                    rag, detail, data = location("rag_root"), location("detail_root"), location("data_root")
                    if not data.is_dir() or rag == detail:
                        raise ValueError("dataset inputs and distinct index roots are required")
                    feedback = location("feedback_root")
                    if any(feedback.is_relative_to(root) or root.is_relative_to(feedback) for root in (rag, detail, data)):
                        raise ValueError("dataset feedback must remain outside knowledge assets")
                    runtime = load_config(runtime_path)
                    encoder = _shared_encoder(app.state.search_service, location("runtime_manifest_path"))
                    service = None
                    child = None
                    try:
                        service = SearchService.open(output_root=rag, config_path=runtime_path, project_root=project,
                            data_root=data, detail_output_root=detail,
                            hybrid_config_path=location("hybrid_config_path"),
                            vector_manifest_path=location("vector_manifest_path"),
                            runtime_manifest_path=location("runtime_manifest_path"), embedding_adapter=encoder,
                            mount_context=mount_ctx)
                        if entry.get("rag_build_id") != service.repository.build_id:
                            raise ValueError("dataset RAG build does not match registration")
                        # Reject a foreign corpus even when two datasets reuse entity IDs.
                        if service.repository.has_foreign_chunk_sources(key):
                            raise ValueError("dataset source ownership mismatch")
                        base_image_store = getattr(app.state, "entry_images", None)
                        source_image_stores = {"eldenring": base_image_store} if base_image_store is not None else None
                        child = create_app(service, output_root=rag, config_path=runtime_path, project_root=project,
                            detail_output_root=detail, dataset_id=key, ui_enabled=False, ui_default_entry=False,
                            feedback_config=replace(runtime.feedback, directory=str(feedback)),
                            entry_images_root=location("images_root") if entry.get("images_root") else None,
                            entry_image_mapping_path=location("image_mapping_manifest") if entry.get("image_mapping_manifest") else None,
                            source_image_stores=source_image_stores,
                            mount_context=mount_ctx)
                        if child.state.detail_diagnostics.get("build_id") != entry.get("detail_build_id") or child.state.detail_diagnostics.get("status") != "ready":
                            detail_err = str(child.state.detail_diagnostics.get("detail") or "")
                            if is_overlay_entry and (
                                child.state.detail_diagnostics.get("overlay_baseline_error")
                                or "overlay base" in detail_err.lower()
                            ):
                                raise OverlayBaselineError(detail_err or "dataset detail overlay baseline mismatch")
                            raise ValueError("dataset detail build does not match registration")
                        if entry.get("image_mapping_manifest"):
                            images = child.state.entry_images
                            mapping = images.mapping_meta if images else None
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
                    except (OverlayBaselineError, VectorStoreIntegrityError) as exc:
                        if service is not None:
                            service.close()
                        if child is not None:
                            if child.state.detail_projection_service is not None:
                                child.state.detail_projection_service.close()
                            if child.state.catalog_service is not None:
                                child.state.catalog_service.close()
                        if is_overlay_entry:
                            app.state.dataset_mount_errors[key] = str(exc)
                            continue
                        raise
                    except Exception:
                        if service is not None:
                            service.close()
                        if child is not None:
                            if child.state.detail_projection_service is not None:
                                child.state.detail_projection_service.close()
                            if child.state.catalog_service is not None:
                                child.state.catalog_service.close()
                        raise
                    child.state.dataset_owns_service = True
                    app.state.dataset_apps[key] = child
                    prefix = f"/datasets/{key}"
                    app.mount(prefix, child, name=f"dataset-{key}")
                    choices.append({
                        "id": key,
                        "label": entry["label"],
                        "version": entry.get("version"),
                        "api_prefix": prefix,
                        "available": True,
                        "capabilities": _dataset_capabilities(child),
                        **metadata,
                    })
        except Exception:
            for child in app.state.dataset_apps.values():
                child.state.search_service.close()
                if child.state.detail_projection_service is not None:
                    child.state.detail_projection_service.close()
                if child.state.catalog_service is not None:
                    child.state.catalog_service.close()
            raise

    @app.get("/v1/datasets")
    def datasets() -> dict[str, Any]:
        return {"default": "eldenring", "datasets": choices}

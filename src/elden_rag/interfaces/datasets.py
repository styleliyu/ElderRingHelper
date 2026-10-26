"""Explicit dataset applications with independent services and session stores."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re
from typing import Any

from fastapi import FastAPI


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
        adapter._verify_file((runtime_path.parent / runtime[key]).resolve(), runtime[digest], name=key)
    return adapter


def install_datasets(app: FastAPI, path: Path | str | None) -> None:
    from elden_rag.application.search_service import SearchService
    from elden_rag.config import load_config
    from elden_rag.interfaces.api import create_app

    app.state.dataset_apps = {}
    choices: list[dict[str, Any]] = [{"id": "eldenring", "label": "游戏原版", "api_prefix": "", "available": app.state.search_service is not None}]
    if path is not None:
        config_path = Path(path).resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config.get("schema_version") != 1 or not isinstance(config.get("datasets"), list):
            raise ValueError("dataset registry must use schema_version=1 and datasets")
        try:
            for entry in config["datasets"]:
                key = entry["id"]
                if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", key) or key == "eldenring" or key in app.state.dataset_apps:
                    raise ValueError("invalid or duplicate dataset registration")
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
                service = SearchService.open(output_root=rag, config_path=runtime_path, project_root=project,
                    data_root=data, detail_output_root=detail,
                    hybrid_config_path=location("hybrid_config_path"),
                    vector_manifest_path=location("vector_manifest_path"),
                    runtime_manifest_path=location("runtime_manifest_path"), embedding_adapter=encoder)
                child = None
                try:
                    if entry.get("rag_build_id") != service.repository.build_id:
                        raise ValueError("dataset RAG build does not match registration")
                    # Reject a foreign corpus even when two datasets reuse entity IDs.
                    if any(source["dataset"] != key for row in service.repository.iter_chunks() for source in row["sources"]):
                        raise ValueError("dataset source ownership mismatch")
                    child = create_app(service, output_root=rag, config_path=runtime_path, project_root=project,
                        detail_output_root=detail, dataset_id=key, ui_enabled=False, ui_default_entry=False,
                        feedback_config=replace(runtime.feedback, directory=str(feedback)),
                        entry_images_root=location("images_root") if entry.get("images_root") else None)
                    if child.state.detail_diagnostics.get("build_id") != entry.get("detail_build_id") or child.state.detail_diagnostics.get("status") != "ready":
                        raise ValueError("dataset detail build does not match registration")
                    projection = child.state.detail_projection_service
                    baseline = projection.repository.manifest.get("rag_baseline", {}) if projection is not None else {}
                    if baseline.get("build_id") != service.repository.build_id or baseline.get("database_sha256") != service.repository.manifest["database_sha256"]:
                        raise ValueError("dataset detail/RAG source binding mismatch")
                    if entry.get("require_hybrid", True) and service.vector_retriever is None:
                        raise ValueError("registered dataset requires its bound vector runtime")
                except Exception:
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
                choices.append({"id": key, "label": entry["label"], "version": entry.get("version"),
                                "api_prefix": prefix, "available": True})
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

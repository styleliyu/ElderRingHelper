"""Bind the read-only player-v4 rehearsal folder to a disposable, local runtime."""
from __future__ import annotations

import base64
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from typing import Any

from scripts.visual_capacity_probes import selected


RELEASE = "player-v4"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def source_digest(project: Path) -> str:
    """Identify the actual local sources and runtime settings, even in a Git-free image."""
    files = [
        *(project / "src/elden_rag").rglob("*.py"),
        *(project / "config/rag").glob("*.toml"),
        *(project / "scripts").glob("*visual_capacity*.py"),
        project / "config/rag/catalog-release.json",
        project / "scripts/smoke_catalog_release.py",
    ]
    manifest = {path.relative_to(project).as_posix(): digest(path) for path in files}
    return sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def _location(root: Path, path: Path) -> Path:
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise ValueError("asset outside the isolated bundle")
    return resolved


def registry(bundle: Path, out: Path) -> Path:
    """Rewrite only a new registry. Runtime inputs are fixed to the same rehearsal tree."""
    from elden_rag.evaluation.catalog_release import check_registry, expectations

    root = bundle / "release"
    source = _location(bundle, root / "registry.json")
    data = json.loads(source.read_bytes())
    if data.get("schema_version") != 2:
        raise ValueError("expected versioned registry")
    spec = expectations(RELEASE)
    if sorted(row["id"] for row in data["datasets"]) != ["convergence", "the-hollow-throne"]:
        raise ValueError("expected two player-v4 mods")
    for row in data["datasets"]:
        name = row["id"]
        rag = _location(bundle, root / name / "rag")
        builds = _location(bundle, rag / spec[name]["rag"][0])
        row.update(
            project_root=str(Path.cwd()),
            config_path=str(Path.cwd() / "config/rag/local-full.toml"),
            hybrid_config_path=str(Path.cwd() / "config/rag/hybrid-serving.toml"),
            rag_root=str(rag),
            detail_root=str(_location(bundle, root / name / "detail")),
            data_root=str(_location(bundle, bundle / "data")),
            images_root=str(_location(bundle, bundle / "images" / name)),
            image_mapping_manifest=str(_location(bundle, bundle / "images" / (name + ".json"))),
            runtime_manifest_path=str(_location(bundle, bundle / "bge/runtime-manifest.json")),
            vector_manifest_path=str(_location(bundle, builds / "hybrid/vector-manifest.json")),
            feedback_root=str(out / "feedback" / name),
        )
    target = out / "registry.json"
    with target.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    check_registry(target, catalog_version=RELEASE)
    return target


def bind(bundle: Path, mode: str, spec: dict) -> None:
    for key in tuple(os.environ):
        if key.startswith("ELDEN_RAG_"):
            del os.environ[key]
    rag = bundle / "release/eldenring/rag" / spec["eldenring"]["rag"][0]
    locations = {
        "DATA_ROOT": bundle / "data",
        "VECTOR_MANIFEST": rag / "hybrid/vector-manifest.json",
        "ONNX_MANIFEST": bundle / "bge/runtime-manifest.json",
    }
    if "text" in selected(mode):
        locations.update(VISUAL_ROOT=bundle / "m1", VISUAL_ENCODER_ROOT=bundle / "encoder")
    if "similar" in selected(mode):
        locations["ICON_ROOT"] = bundle / "m2"
    if "upload" in selected(mode):
        locations["ICON_GALLERY_ROOT"] = bundle / "m2"
    os.environ.update({"ELDEN_RAG_" + key: str(_location(bundle, path)) for key, path in locations.items()})


def application(bundle: Path, out: Path) -> Any:
    from elden_rag.config import FeedbackConfig
    from elden_rag.interfaces.api import create_app

    base = bundle / "release/eldenring"
    return create_app(
        project_root=Path.cwd(), output_root=_location(bundle, base / "rag"),
        detail_output_root=_location(bundle, base / "detail"),
        config_path=Path.cwd() / "config/rag/local-full.toml",
        entry_images_root=_location(bundle, bundle / "images/eldenring"),
        datasets_config_path=out / "registry.json", ui_enabled=False, ui_default_entry=False,
        feedback_config=FeedbackConfig(directory=out / "feedback/eldenring"),
    )


def sample_rgb(bundle: Path) -> str:
    path = _location(bundle, bundle / "sample.rgb")
    if path.stat().st_size != 224 * 224 * 3:
        raise ValueError("expected a raw, 224 by 224 RGB icon probe")
    return base64.b64encode(path.read_bytes()).decode("ascii")

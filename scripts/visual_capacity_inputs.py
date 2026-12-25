"""Bind a read-only rehearsal folder to a disposable, local runtime."""
from __future__ import annotations

import base64
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
from typing import Any

from scripts.visual_capacity_probes import selected


RELEASE = "player-v4"
CATALOG_VERSIONS = (RELEASE, "player-v5")
MODEL_FILES = {
    "encoder_layout": "encoder/encoder-layout.json",
    "intent": "intent/model.json",
    "scaling": "scaling/scaling-manifest.json",
}


def checked_pin(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("expected a lowercase SHA-256")
    return value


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


def _read_only(path: Path) -> bool:
    return bool(os.statvfs(path).f_flag & os.ST_RDONLY)


def guide_paths(bundle: Path, paths: tuple[Path, ...]) -> tuple[Path, ...]:
    """Accept separately approved files on the read-only input mount only."""
    if paths and not _read_only(bundle):
        raise ValueError("guide pins require a read-only bundle")
    resolved = []
    for path in paths:
        candidate = bundle / path
        pin = _location(bundle, candidate)
        if (pin != candidate or not pin.is_file() or not _read_only(pin)
                or pin.relative_to(bundle).parts[0] in {
                    "release", "data", "images", "m1", "m2", "bge", "encoder", "intent", "scaling",
                }):
            raise ValueError("use an independent read-only guide pin outside the runtime assets")
        resolved.append(pin)
    return tuple(resolved)


def control_digests(bundle: Path, pins: tuple[Path, ...]) -> dict[Path, str]:
    """Freeze verification inputs before parsing the pins and rewriting the registry."""
    if not pins:
        return {}
    source = _location(bundle, bundle / "release/registry.json")
    return {path: digest(path) for path in (*pins, source)}


def input_digests(bundle: Path, spec: dict, guide_pins: tuple[Path, ...]) -> dict[str, str]:
    result: dict[str, str] = {}

    def include(item: str) -> Path:
        path = _location(bundle, bundle / item)
        result[item] = digest(path)
        return path

    for item in ("release/registry.json", "bge/runtime-manifest.json", "sample.rgb"):
        include(item)
    for pin in guide_pins:
        include(pin.relative_to(bundle).as_posix())
    for name, release in spec.items():
        if name == "baseline":
            continue
        if "publication" not in release:
            include(f"m1/{name}/visual-manifest.json")
            include(f"m2/{name}/icon-manifest.json")
            continue
        for layer in ("rag", "detail"):
            base = f"release/{name}/{layer}"
            build, sha = release[layer]
            database = f"{base}/{build}/knowledge.sqlite3"
            include(f"{base}/current-manifest.json")
            include(database)
            if result[database] != sha:
                raise ValueError(f"{name}/{layer}: database differs from guide pin")
            include(f"{base}/{build}/serving-reads.sqlite3")
        vector = include(f"release/{name}/rag/{release['rag'][0]}/hybrid/vector-manifest.json")
        metadata = json.loads(vector.read_bytes())
        if (metadata.get("selection", {}).get("dataset_id") != name
                or metadata.get("plan_id") != release["publication"]["identity"]["release"]
                or [metadata.get("build_id"), metadata.get("database_sha256")] != release["rag"]):
            raise ValueError(f"{name}: vector manifest differs from guide pin")
    return result


def _unique_keys(pairs: list[tuple[str, Any]], kind: str = "registry") -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError(f"duplicate {kind} field")
    return fields


def _model_file(bundle: Path, item: str) -> Path:
    requested = bundle / item
    path = _location(bundle, requested)
    if (path != requested or requested.is_symlink() or not path.is_file()
            or not _read_only(bundle) or not _read_only(path)):
        raise ValueError("expected a regular model file on the read-only bundle")
    return path


def model_digests(bundle: Path, spec: dict, pins: dict[str, str]) -> dict[str, str]:
    """Verify independent approvals before any worker opens the optional inputs."""
    files = {}
    for name, pin in pins.items():
        item = MODEL_FILES[name]
        if checked_pin(pin) != digest(_model_file(bundle, item)):
            raise ValueError(f"{name} differs from approved SHA-256")
        files[item] = pin
    if "encoder_layout" in pins:
        # The runtime verifies the layout and all three hashes against each M1 catalog.
        for name in ("int8.onnx", "tokens.json", "tokens.u8"):
            _model_file(bundle, f"encoder/{name}")
    if "scaling" in pins:
        from elden_rag.storage.scaling_bundle import BUNDLE_FORMAT

        manifest = bundle / MODEL_FILES["scaling"]
        if manifest.stat().st_size > 64 * 1024:
            raise ValueError("oversized scaling manifest")
        data = json.loads(manifest.read_bytes(), object_pairs_hook=lambda pairs: _unique_keys(pairs, "scaling"))
        sources = {checked_pin(row["detail"][1]) for name, row in spec.items()
                   if name != "baseline" and "publication" not in row}
        if (not isinstance(data, dict) or data.keys() != {"format", "indexes"} or data["format"] != BUNDLE_FORMAT
                or not isinstance(data["indexes"], dict) or data["indexes"].keys() != sources):
            raise ValueError("scaling manifest does not match the selected detail builds")
        for source, pin in data["indexes"].items():
            item = f"scaling/{source}.sqlite3"
            if checked_pin(pin) != digest(_model_file(bundle, item)):
                raise ValueError("scaling index differs from the approved manifest")
            files[item] = pin
    return files


def registry(bundle: Path, out: Path, *, catalog_version: str = RELEASE, guide_pins: tuple[Path, ...] = ()) -> Path:
    """Rewrite only a new registry. Runtime inputs are fixed to the same rehearsal tree."""
    from elden_rag.evaluation.catalog_release import check_registry, expectations, serving_order

    if catalog_version not in CATALOG_VERSIONS:
        raise ValueError("unsupported rehearsal catalog version")
    root = _location(bundle, bundle / "release")
    source = _location(bundle, root / "registry.json")
    data = json.loads(source.read_bytes(), object_pairs_hook=_unique_keys)
    if not isinstance(data, dict) or data.get("schema_version") != 2 or not isinstance(data.get("datasets"), list):
        raise ValueError("expected versioned registry")
    options = {"guide_pins": guide_paths(bundle, guide_pins)} if guide_pins else {}
    spec = expectations(catalog_version, **options)
    expected = spec.keys() - {"baseline", "eldenring"}
    if (len(data["datasets"]) != len(expected)
            or any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in data["datasets"])
            or {row["id"] for row in data["datasets"]} != expected):
        raise ValueError(f"expected {catalog_version} mods and exactly the pinned guides")
    serving_order(root, spec)
    for row in data["datasets"]:
        name = row["id"]
        guide = "publication" in spec[name]
        rag = _location(bundle, root / name / "rag")
        builds = _location(bundle, rag / spec[name]["rag"][0])
        row.update(
            project_root=str(Path.cwd()),
            config_path=str(Path.cwd() / "config/rag/local-full.toml"),
            hybrid_config_path=str(Path.cwd() / "config/rag/hybrid-serving.toml"),
            rag_root=str(rag),
            detail_root=str(_location(bundle, root / name / "detail")),
            data_root=str(_location(bundle, root / name if guide else bundle / "data")),
            runtime_manifest_path=str(_location(bundle, bundle / "bge/runtime-manifest.json")),
            vector_manifest_path=str(_location(bundle, builds / "hybrid/vector-manifest.json")),
            feedback_root=str(out / "feedback" / name),
        )
        if not guide:
            row.update(
                images_root=str(_location(bundle, bundle / "images" / name)),
                image_mapping_manifest=str(_location(bundle, bundle / "images" / (name + ".json"))),
            )
    target = out / "registry.json"
    with target.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    check_registry(target, catalog_version=catalog_version, **options)
    return target


def bind(bundle: Path, mode: str, spec: dict, pins: dict[str, str] | None = None) -> None:
    for key in tuple(os.environ):
        if key.startswith("ELDEN_RAG_"):
            del os.environ[key]
    rag = bundle / "release/eldenring/rag" / spec["eldenring"]["rag"][0]
    locations = {
        "DATA_ROOT": bundle / "data",
        "VECTOR_MANIFEST": rag / "hybrid/vector-manifest.json",
        "ONNX_MANIFEST": bundle / "bge/runtime-manifest.json",
    }
    pins = pins or {}
    approved = {}
    if "intent" in pins:
        locations["INTENT_MODEL"] = _model_file(bundle, MODEL_FILES["intent"])
        approved["INTENT_SHA256"] = checked_pin(pins["intent"])
    if "scaling" in pins:
        locations["SCALING_MANIFEST"] = _model_file(bundle, MODEL_FILES["scaling"])
        approved["SCALING_SHA256"] = checked_pin(pins["scaling"])
    if "text" in selected(mode):
        locations.update(VISUAL_ROOT=bundle / "m1", VISUAL_ENCODER_ROOT=bundle / "encoder")
        if "encoder_layout" in pins:
            _model_file(bundle, MODEL_FILES["encoder_layout"])
            approved["VISUAL_ENCODER_LAYOUT_SHA256"] = checked_pin(pins["encoder_layout"])
    if "similar" in selected(mode):
        locations["ICON_ROOT"] = bundle / "m2"
    if "upload" in selected(mode):
        locations["ICON_GALLERY_ROOT"] = bundle / "m2"
    os.environ.update({"ELDEN_RAG_" + key: str(_location(bundle, path)) for key, path in locations.items()})
    os.environ.update({"ELDEN_RAG_" + key: value for key, value in approved.items()})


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

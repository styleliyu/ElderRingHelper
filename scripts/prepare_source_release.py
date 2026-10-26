"""Prepare/verify private movable source assets, never an application release.

The resulting bundle cannot authorize activation: canonical entries, numeric
projections, dataset-scoped application flows and answer acceptance are separate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
from typing import Any

from elden_rag.application.source_search import SourceSearchService
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.vector_store import NumpyVectorStore


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def member(root: Path, value: str) -> Path:
    """Bundle references use portable relative POSIX paths only."""
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ValueError("invalid portable bundle path")
    relative = PurePosixPath(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("bundle path escapes its root")
    path = root.joinpath(*relative.parts)
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("bundle members must remain inside their root without symlinks")
    return path


def _copy(source: Path, target: Path) -> None:
    if not source.is_file():
        raise ValueError(f"required source asset is missing: {source.name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def build(dataset_root: Path, output: Path) -> dict[str, Any]:
    root, output = dataset_root.resolve(), output.resolve()
    metadata = read_json(root / "dataset.json")
    settings = read_json(root / "embedding-config.json")
    runtime_path = (root / settings["runtime_manifest_path"]).resolve()
    runtime = read_json(runtime_path)
    model = (runtime_path.parent / runtime["model_file"]).resolve()
    tokenizer = (runtime_path.parent / runtime["tokenizer_file"]).resolve()
    for source in (root, runtime_path.parent, tokenizer.parent):
        if output.is_relative_to(source) or source.is_relative_to(output):
            raise ValueError("output must be separate from all source asset directories")
    if output.exists():
        raise FileExistsError("output already exists; use a new candidate directory")
    with ReadOnlyRepository.open_current(root / "rag") as repository:
        vector_path = (root / metadata["vector_manifest"]).resolve()
        if not vector_path.is_relative_to(root) or vector_path.parent != repository.database_path.parent / "hybrid":
            raise ValueError("selected vectors are outside the source build")
        with NumpyVectorStore.open(vector_path) as store:
            if metadata["rag_build_id"] != repository.build_id or store.build_id != repository.build_id:
                raise ValueError("source dataset/build mismatch")
            if store.manifest["database_sha256"] != repository.manifest["database_sha256"]:
                raise ValueError("source database/vector binding mismatch")
            for key in ("candidate", "protocol"):
                if settings[key] != store.manifest[key]:
                    raise ValueError("source embedding contract mismatch")
            counts = repository.counts()
            output.mkdir(parents=True, exist_ok=False)
            target = output / "dataset"
            # Copy only active runtime assets, not raw dumps, reports or inputs.
            for path in (root / "rag/current-manifest.json", repository.database_path,
                         repository.database_path.parent / "build-manifest.json", vector_path,
                         store.vectors_path, store.sidecar_path):
                _copy(path, target / path.relative_to(root))
            _copy(model, output / "runtime/model.onnx")
            _copy(tokenizer, output / "runtime/tokenizer.json")
            runtime.update(model_file="model.onnx", tokenizer_file="tokenizer.json")
            write_json(output / "runtime/runtime-manifest.json", runtime)
            metadata.update(database=repository.database_path.relative_to(root).as_posix(),
                            vector_manifest=vector_path.relative_to(root).as_posix(),
                            raw_sources=None, raw_sources_included=False, serving_activated=False)
            settings["runtime_manifest_path"] = "../runtime/runtime-manifest.json"
            write_json(target / "dataset.json", metadata)
            write_json(target / "embedding-config.json", settings)
    # Populate the cache before a read-only deployment. No model inference yet.
    with SourceSearchService.open(target, cache_root=output / "cache") as service:
        if service.projection_cache_status != "built":
            raise ValueError("new bundle must contain a freshly prepared source projection")
    files = [{"path": path.relative_to(output).as_posix(), "bytes": path.stat().st_size,
              "sha256": digest(path)} for path in sorted(output.rglob("*")) if path.is_file()]
    manifest = {"bundle_version": "source-assets-v1", "dataset_id": metadata["dataset_id"],
                "build_id": metadata["rag_build_id"], "activation_allowed": False,
                "purpose": "private source assets only; full application integration pending",
                "counts": counts, "files": files}
    # Manifest is written last. Failure leaves an incomplete candidate, never a release.
    write_json(output / "bundle-manifest.json", manifest)
    return {"bundle_version": manifest["bundle_version"], "files": len(files),
            "bytes": sum(row["bytes"] for row in files), "activation_allowed": False, "counts": counts}


def validate_files(root: Path) -> dict[str, Any]:
    root = root.resolve()
    manifest = read_json(root / "bundle-manifest.json")
    if manifest.get("bundle_version") != "source-assets-v1" or manifest.get("activation_allowed") is not False:
        raise ValueError("not an inactive source-assets candidate")
    expected = set()
    for entry in manifest["files"]:
        path = member(root, entry["path"])
        if entry["path"] in expected or entry["path"] == "bundle-manifest.json":
            raise ValueError("duplicate or self-referential bundle file")
        expected.add(entry["path"])
        if not path.is_file() or path.stat().st_size != entry["bytes"] or digest(path) != entry["sha256"]:
            raise ValueError(f"bundle integrity failed: {entry['path']}")
    actual = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
    if actual != expected | {"bundle-manifest.json"}:
        raise ValueError("bundle contains unlisted or missing files")
    metadata = read_json(root / "dataset/dataset.json")
    settings = read_json(root / "dataset/embedding-config.json")
    if metadata["dataset_id"] != manifest["dataset_id"] or metadata["rag_build_id"] != manifest["build_id"]:
        raise ValueError("bundle identity differs from dataset")
    member(root / "dataset", metadata["vector_manifest"])
    member(root / "dataset", metadata["database"])
    if settings["runtime_manifest_path"] != "../runtime/runtime-manifest.json":
        raise ValueError("bundle encoder must use its relative runtime")
    runtime = read_json(root / "runtime/runtime-manifest.json")
    for key in ("model_file", "tokenizer_file"):
        member(root / "runtime", runtime[key])
    return manifest


def verify(root: Path, *, name_query: str, description_query: str) -> dict[str, Any]:
    if not name_query.strip() or not description_query.strip():
        raise ValueError("both representative queries must be nonempty")
    root = root.resolve()
    manifest = validate_files(root)
    with SourceSearchService.open(root / "dataset", cache_root=root / "cache") as service:
        if service.projection_cache_status != "hit":
            raise ValueError("prepared bundle projection cache was not reusable")
        counts = service.repository.counts()
        if counts != manifest["counts"]:
            raise ValueError("bundle counts differ from the bound source database")
        named = service.search(name_query)
        semantic = service.search(description_query)
        if named["status"] != "matched" or named["match_kind"] != "exact":
            raise ValueError("representative exact name did not match")
        if semantic["status"] != "matched" or not semantic["channels"]["vector_candidates"]:
            raise ValueError("representative semantic query did not exercise the local encoder")
        return {"asset_validation": "passed", "dataset_id": service.dataset_id,
                "build_id": service.build_id, "counts": counts, "projection_cache": "hit",
                "name_query": {"query": name_query, "match_kind": named["match_kind"],
                               "results": len(named["results"])},
                "semantic_query": {"query": description_query, "channels": semantic["channels"],
                                   "results": len(semantic["results"])},
                "activation_allowed": False,
                "limitations": ["source assets only", "no canonical detail/numeric/answer acceptance",
                                "runtime OS and container must be validated separately"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pack = commands.add_parser("build")
    pack.add_argument("--dataset-root", type=Path, required=True)
    pack.add_argument("--output", type=Path, required=True)
    check = commands.add_parser("verify")
    check.add_argument("--bundle-root", type=Path, required=True)
    check.add_argument("--name-query", required=True)
    check.add_argument("--description-query", required=True)
    args = parser.parse_args()
    result = (build(args.dataset_root, args.output) if args.command == "build" else
              verify(args.bundle_root, name_query=args.name_query, description_query=args.description_query))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

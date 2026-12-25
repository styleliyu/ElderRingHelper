"""Prepare scaling accelerators outside a candidate tree, publishing the manifest last."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from elden_rag.evaluation.catalog_release import expectations
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.scaling_bundle import BUNDLE_FORMAT
from elden_rag.storage.scaling_index import build_scaling_index, open_scaling_index


def build_scaling_bundle(tree: Path, output: Path, version: str) -> dict[str, Any]:
    source = tree.resolve(strict=True)
    dest = output.resolve()
    if dest.is_relative_to(source) or source.is_relative_to(dest) or output.is_symlink():
        raise ValueError("the scaling output must be separate from the input tree")
    selected = expectations(version)
    if "baseline" not in selected:
        raise ValueError("a complete content release is required")
    builds = {name: entry["detail"] for name, entry in selected.items() if name != "baseline"}
    if not builds or len({sha for _, sha in builds.values()}) != len(builds):
        raise ValueError("non-unique scaling inputs")
    dest.mkdir(parents=True, exist_ok=False)
    reports = {}
    indexes = {}
    for name, (build, database) in builds.items():
        directory = source / name / "detail"
        if directory.resolve() != directory:
            raise ValueError("unexpected scaling input location")
        with DetailReadOnlyRepository.open_current(directory) as repo:
            if (repo.build_id != build or repo.manifest.get("database_sha256") != database
                    or not repo.database_path.resolve().is_relative_to(directory)):
                raise ValueError("unexpected scaling input version")
            path = dest / (database + ".sqlite3")
            report = build_scaling_index(repo, path)
            if report["dataset"] != name or report["build_id"] != build:
                raise ValueError("unexpected scaling index owner")
            open_scaling_index(repo, path, report["sha256"]).close()
            reports[name] = report
            indexes[database] = report["sha256"]
    manifest = json.dumps({"format": BUNDLE_FORMAT, "indexes": indexes}, sort_keys=True).encode("utf-8")
    with (dest / "scaling-manifest.json").open("xb") as handle:
        handle.write(manifest)
    return {"catalog_version": version, "manifest_sha256": hashlib.sha256(manifest).hexdigest(), "datasets": reports}

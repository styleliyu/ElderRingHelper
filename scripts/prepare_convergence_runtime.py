"""Write an explicit local registry for a validated canonical candidate."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from elden_rag.ingest.convergence import save_json
from elden_rag.storage import ReadOnlyRepository, DetailReadOnlyRepository
from elden_rag.storage.vector_store import NumpyVectorStore


def prepare(candidate: Path, output: Path, project: Path) -> dict:
    candidate, output, project = candidate.resolve(), output.resolve(), project.resolve()
    if output.exists() or output.is_relative_to(candidate) or candidate.is_relative_to(output):
        raise ValueError("runtime preparation requires a new independent output directory")
    metadata = json.loads((candidate / "dataset.json").read_text(encoding="utf-8"))
    settings = json.loads((candidate / "embedding-config.json").read_text(encoding="utf-8"))
    if metadata["dataset_id"] != "convergence" or metadata["vector_status"] != "built":
        raise ValueError("a canonical Convergence vector candidate is required")
    with ReadOnlyRepository.open_current(candidate / "rag") as rag, DetailReadOnlyRepository.open_current(candidate / "detail") as detail, NumpyVectorStore.open(candidate / metadata["vector_manifest"]) as vectors:
        baseline = detail.manifest["rag_baseline"]
        if (rag.build_id != metadata["rag_build_id"] or detail.build_id != metadata["detail_build_id"]
            or vectors.build_id != rag.build_id or baseline["build_id"] != rag.build_id
            or baseline["database_sha256"] != rag.manifest["database_sha256"]
            or vectors.manifest["database_sha256"] != rag.manifest["database_sha256"]):
            raise ValueError("canonical candidate source binding mismatch")
    output.mkdir(parents=True, exist_ok=False)
    config_path = output / "runtime.local.toml"
    text = (project / "config/rag/local-full.toml").read_text(encoding="utf-8")
    for key in ("quest_enabled", "quest_search_enabled", "quest_player_enabled"):
        text = text.replace(f"{key} = true", f"{key} = false")
    config_path.write_text(text, encoding="utf-8")
    registry = {"schema_version": 1, "datasets": [{
        "id": "convergence", "label": "法魂 Mod", "version": metadata["package_version_marker"],
        "project_root": str(project), "config_path": str(config_path), "data_root": str(candidate / "data"),
        "rag_root": str(candidate / "rag"), "detail_root": str(candidate / "detail"),
        "rag_build_id": metadata["rag_build_id"], "detail_build_id": metadata["detail_build_id"],
        "vector_manifest_path": str(candidate / metadata["vector_manifest"]),
        "hybrid_config_path": str(project / "config/rag/hybrid-serving.toml"),
        "runtime_manifest_path": str((candidate / settings["runtime_manifest_path"]).resolve()),
        "feedback_root": str(output / "feedback/convergence"), "require_hybrid": True,
    }]}
    save_json(output / "datasets.local.json", registry)
    return {"registry": str(output / "datasets.local.json"), "activated": False,
            "rag": metadata["rag_build_id"], "detail": metadata["detail_build_id"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.candidate, args.output, Path(__file__).resolve().parents[1]), ensure_ascii=False))

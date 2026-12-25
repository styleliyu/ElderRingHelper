"""Coordinate the offline projection of the reviewed standard-mode dataset."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Any

from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.evaluation.baseline.inputs import digest, read, vector_path
from elden_rag.evaluation.build.derived import PROJECT_ROOT, build_vector_index, prepare_fuzzy
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.ingest.tht_snapshot import inject_mechanics_into_snapshot, load_standard_snapshot
from elden_rag.storage.snapshot_writer import write_snapshot_pair


def project_tht_from_standard(
    *,
    standard_store_path: Path | None = None,
    standard_db: sqlite3.Connection | None = None,
    review_manifest_path: Path,
    output_dir: Path,
    release_version: str = THT_RELEASE_VERSION,
    prepare_serving: bool = True,
    build_vectors: bool = True,
    extra_build_salt: str = "",
    mechanics_declarations_path: Path | None = None,
) -> dict[str, Any]:
    """Project verified standard store + Stage-3 review manifest into rag/detail (+ serving & vectors)."""
    review_manifest = json.loads(review_manifest_path.read_text(encoding="utf-8"))
    snapshot = load_standard_snapshot(
        standard_store_path,
        review_manifest,
        release_version,
        standard_db=standard_db,
    )
    mechanics_sha, mechanics_count = inject_mechanics_into_snapshot(
        snapshot, mechanics_declarations_path, release_version
    )

    store_sha = digest(standard_store_path) if standard_store_path and standard_db is None else None
    rag_pointer, detail_pointer = write_snapshot_pair(
        output_dir, snapshot=snapshot, dataset_id=DATASET_ID, release_version=release_version,
        category_label="重回巅峰词条", chunk_version="tht-chunk-v1",
        data_version=f"sha256:{store_sha}" if store_sha else None,
        bindings={"standard_store_sha256": store_sha, "review_manifest_sha256": digest(review_manifest_path),
                  "mechanics_declarations_sha256": mechanics_sha, "salt": extra_build_salt},
    )
    rag_folder, detail_folder = output_dir / "rag", output_dir / "detail"
    if prepare_serving:
        prepare_search(rag_folder)
        prepare_fuzzy(rag_folder, PROJECT_ROOT / "config/rag/fuzzy.toml")
        prepare_catalog(detail_folder, detail=True)

    vector_info = None
    if build_vectors:
        vector_info = build_vector_index(rag_folder, release_version, DATASET_ID,
                                         read(vector_path("eldenring")), max_workers=8)

    primary_count = sum(1 for e in snapshot["entities"] if e["identity_primary"] == 1)
    return {
        "dataset_id": DATASET_ID,
        "release_version": release_version,
        "rag": rag_pointer,
        "detail": detail_pointer,
        "counts": {
            "entities": len(snapshot["entities"]),
            "primary_entities": primary_count,
            "stats": len(snapshot["stats_rows"]),
            "detail_records": len(snapshot["detail_records"]),
            "weapon_skill_relations": len(snapshot["wsr_rows"]),
            "acquisitions": len(snapshot["acquisitions"]),
            "recipes": len(snapshot["recipes"]),
            "recipe_ingredients": len(snapshot["recipe_ingredients"]),
            "drops": len(snapshot["drops"]),
            "enrichments": len(snapshot["enrichments"]),
            "mechanics": mechanics_count,
        },
        "vectors": vector_info,
    }

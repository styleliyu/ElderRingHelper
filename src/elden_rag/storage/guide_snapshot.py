"""Write reviewed guide links inside the staging directory owned by build_package."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
from typing import Any

from elden_rag.config.lexical import load_lexical_config
from elden_rag.domain.guide import GUIDE_LINK_KINDS, guide_id
from elden_rag.storage import snapshot_writer
from elden_rag.storage.overlay import canonical_json, sha256_file, sha256_text


def write_guide_snapshot_pair(output: Path, *, snapshot: dict[str, Any], dataset_id: str,
                              release_version: str, data_version: str, category_label: str,
                              chunk_version: str, bindings: dict[str, Any]) -> tuple[dict, dict]:
    """Bind both projections to the same links and bind detail to the completed RAG database."""
    if any((output / key).exists() for key in ("rag", "detail")):
        raise FileExistsError("guide projections require fresh roots")
    if (not snapshot.get("guide_links") or not snapshot.get("links_sha256") or not snapshot.get("guide_texts")
            or any(snapshot.get(key) for key in ("stats_rows", "acquisitions", "detail_records", "wsr_rows",
                                                 "recipes", "recipe_ingredients", "drops", "enrichments"))):
        raise ValueError("expected a linked text-only guide")
    common = dict(dataset_id=guide_id(dataset_id), release_version=release_version, data_version=data_version,
                  chunk_version=chunk_version, category_label=category_label)
    lexical = load_lexical_config(Path(__file__).resolve().parents[3] / "config/rag/lexical.toml")
    link_schema = Path(__file__).with_name("guide_links.sql").read_text(encoding="utf8").format(
        owner="build_id", entity="entity_id", kinds=GUIDE_LINK_KINDS,
    )
    payload = dict(
        **common, bindings={**bindings, "links_sha256": snapshot["links_sha256"]},
        snapshot_sha256=snapshot_writer._content_hash(snapshot),
        projector_sha256=sha256_file(Path(snapshot_writer.__file__)),
        guide_projector_sha256=sha256_file(Path(__file__)), guide_schema_sha256=sha256_text(link_schema),
        fts_candidate=lexical.selected_candidate.candidate_id, lexical_sha256=lexical.sha256,
    )

    def layer(name: str, version: int, prefix: str, filename: str, baseline: dict | None = None) -> dict:
        schema = Path(__file__).with_name(filename)
        manifest = dict(payload, schema_sha256=sha256_file(schema))
        if baseline:
            manifest["rag_baseline"] = baseline
        serialized = canonical_json(manifest)
        digest = sha256_text(serialized)
        build = f"{prefix}-{digest[:16]}"
        folder = output / name
        database = folder / build / "knowledge.sqlite3"
        database.parent.mkdir(parents=True)
        with closing(sqlite3.connect(database)) as db, db:
            db.executescript("PRAGMA foreign_keys=ON; BEGIN;\n" + schema.read_text(encoding="utf8"))
            db.execute("INSERT INTO build_manifest VALUES (?,?,?,?)", (build, version, digest, serialized))
            db.execute(link_schema)
            db.execute("CREATE INDEX guide_links_by_target ON guide_links(build_id,target_id,kind,source_id)")
            # Deferred endpoint keys are checked with the rest of the snapshot after entity insertion.
            db.executemany("INSERT INTO guide_links VALUES(?,?,?,?,?,?,?,?,?)",
                           ((build, *row) for row in snapshot["guide_links"]))
            snapshot_writer._populate_database(db, build_id=build, schema_version=version,
                                               snapshot=snapshot, lexical=lexical, **common)
        pointer = dict(active_build_id=build, schema_version=version, database_sha256=sha256_file(database),
                       database_path=database.relative_to(folder).as_posix(), manifest_sha256=digest)
        if baseline:
            pointer.update(rag_baseline=baseline, options={"detail_game_version": release_version})
        (folder / "current-manifest.json").write_text(canonical_json(pointer) + "\n", encoding="utf8")
        return pointer

    rag = layer("rag", 1, "p1", "schema.sql")
    baseline = dict(build_id=rag["active_build_id"], database_sha256=rag["database_sha256"])
    return rag, layer("detail", 2, "p5", "schema_v2.sql", baseline)

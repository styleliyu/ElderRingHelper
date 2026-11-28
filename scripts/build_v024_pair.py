"""Build the paired v0.2.4 Vanilla + Convergence immutable candidates."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import build_content_candidate as content_builder
import build_convergence_dataset as conv_builder
from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.ingest.chunking import ChunkBuilder, ChunkingConfig
from elden_rag.ingest.content_projection import digest
from elden_rag.ingest.dataset_diff import compare_datasets, load_entities_from_sqlite, load_param_tables
from elden_rag.ingest.entity_linking import EntityLinker
from elden_rag.ingest.starting_classes import build_vanilla_starting_classes
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.detail_builder import DetailSQLiteBuildManifest, activate_detail_build
from elden_rag.storage.fts_builder import aliases_lexicon, build_fts_index, load_lexical_config
from elden_rag.storage.sqlite_builder import SQLiteBuilder, SQLiteBuildManifest
from elden_rag.storage.vector_store import NumpyVectorStore, P22NumpyVectorIndexBuilder


ENRICHMENT_DDL = """
CREATE TABLE entry_enrichments (
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    kind TEXT NOT NULL CHECK (kind IN ('geography', 'biography', 'reviewed_dialogue', 'dialogue_archive', 'dataset_diff', 'starting_class')),
    section_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility = 'local_only'),
    PRIMARY KEY (build_id, entity_id, kind)
);
"""


def _upgrade_enrichments_table(db: sqlite3.Connection) -> None:
    existing = db.execute(
        "SELECT entity_id, build_id, kind, section_json, visibility FROM entry_enrichments"
    ).fetchall()
    db.execute("DROP TABLE entry_enrichments")
    db.executescript(ENRICHMENT_DDL)
    if existing:
        db.executemany("INSERT INTO entry_enrichments VALUES (?, ?, ?, ?, ?)", existing)


def _extract_convergence_raw(archive: Path, target_dir: Path) -> Path:
    marker = target_dir / ".extracted-ok"
    if not marker.is_file():
        if target_dir.exists():
            shutil.rmtree(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive) as zf:
            zf.extractall(target_dir)
        marker.write_text("ok\n", encoding="utf-8")
    for candidate in (target_dir, *target_dir.iterdir()):
        if (candidate / "decoded/regulation-bin/EquipParamWeapon.param.xml").is_file():
            return candidate
    raise FileNotFoundError(f"Could not locate decoded/regulation-bin inside {archive}")


def _build_vectors(
    rag_root: Path,
    *,
    source_rag_root: Path,
    runtime_manifest: Path,
    plan_id: str,
) -> dict[str, int | str]:
    import numpy as np

    with ReadOnlyRepository.open_current(source_rag_root) as old_repo:
        old_vector_manifest = old_repo.database_path.parent / "hybrid/vector-manifest.json"
        with ReadOnlyRepository.open_current(rag_root) as repo, NumpyVectorStore.open(old_vector_manifest) as source:
            target = repo.database_path.parent / "hybrid/vector-manifest.json"
            if target.exists():
                return {"build_id": repo.build_id, "chunks": len(source.chunk_ids), "reused": 0, "encoded": 0, "status": "existing"}
            candidate = EmbeddingCandidate.from_mapping(source.manifest["candidate"])
            protocol = EmbeddingProtocol.from_mapping(source.manifest["protocol"])
            old_chunks = {c["chunk_id"]: c for c in old_repo.iter_chunks()}
            reusable = {
                protocol.document_text(old_chunks[cid]): source.vectors[i]
                for i, cid in enumerate(source.chunk_ids)
                if cid in old_chunks
            }
            chunks = sorted(repo.iter_chunks(), key=lambda row: row["chunk_id"])
            missing = [c for c in chunks if protocol.document_text(c) not in reusable]
            if missing:
                adapter = OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=runtime_manifest)
                encoded = adapter.encode([protocol.document_text(c) for c in missing], batch_size=16)
                for c, vec in zip(missing, encoded):
                    reusable[protocol.document_text(c)] = vec
            matrix = np.stack([reusable[protocol.document_text(c)] for c in chunks])
            result = P22NumpyVectorIndexBuilder(
                vectors_path=target.parent / "vectors.npy",
                sidecar_path=target.parent / "sidecar.json",
                manifest_path=target,
                plan_id=plan_id,
                build_id=repo.build_id,
                chunk_schema_sha256=source.manifest["chunk_schema_sha256"],
                candidate=candidate,
                protocol=protocol,
                query_instruction_mode=source.manifest["query_instruction_mode"],
                vector_top_k=200,
                database_sha256=hashlib.sha256(repo.database_path.read_bytes()).hexdigest(),
                selection={
                    "source": "identical_document_text_reuse",
                    "reused": len(chunks) - len(missing),
                    "encoded": len(missing),
                    "runtime_manifest_path": str(runtime_manifest.resolve()),
                },
            ).build(chunks, matrix, entities={e["entity_id"]: e for e in repo.iter_entities()})
            return {
                "build_id": repo.build_id,
                "chunks": len(chunks),
                "reused": len(chunks) - len(missing),
                "encoded": len(missing),
                "manifest": str(result.manifest_path),
                "vectors_bytes": (target.parent / "vectors.npy").stat().st_size,
            }


def _project_pair(
    baseline_rag_root: Path,
    baseline_detail_root: Path,
    output_dir: Path,
    *,
    tag: str,
    new_entities: list | None = None,
    new_chunks: list | None = None,
    new_enrichments: list[dict] | None = None,
) -> tuple[str, str]:
    with ReadOnlyRepository.open_current(baseline_rag_root) as rag, DetailReadOnlyRepository.open_current(baseline_detail_root) as detail:
        seed = {
            "tag": tag,
            "rag": rag.manifest["database_sha256"],
            "detail": detail.manifest["database_sha256"],
            "new_entities": digest([e.model_dump(mode="json") for e in (new_entities or [])]),
            "new_chunks": digest([c.model_dump(mode="json") for c in (new_chunks or [])]),
            "new_enrichments": digest(new_enrichments or []),
        }
        rag_id = "p1-" + digest(seed)[:16]
        detail_id = "p5-" + digest({**seed, "kind": "detail"})[:16]
        manifests = []

        for kind, repo, build_id, manifest_type in (
            ("rag", rag, rag_id, SQLiteBuildManifest),
            ("detail", detail, detail_id, DetailSQLiteBuildManifest),
        ):
            directory = output_dir / kind / build_id
            directory.mkdir(parents=True, exist_ok=True)
            database = directory / "knowledge.sqlite3"
            if database.exists():
                database.unlink()

            with closing(sqlite3.connect(repo.database_path.resolve().as_uri() + "?mode=ro", uri=True)) as orig, closing(sqlite3.connect(database)) as db:
                orig.backup(db)
                db.execute("PRAGMA foreign_keys=OFF")
                if kind == "detail":
                    _upgrade_enrichments_table(db)
                for table in content_builder.tables(db):
                    if "build_id" in content_builder.columns(db, table):
                        db.execute(f'UPDATE "{table}" SET build_id=?', (build_id,))
                if new_entities:
                    for entity in new_entities:
                        db.execute(
                            "INSERT OR REPLACE INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            SQLiteBuilder._entity_row(build_id, entity),
                        )
                        for alias_row in SQLiteBuilder._alias_rows(build_id, entity):
                            db.execute("INSERT OR IGNORE INTO aliases VALUES (?,?,?,?,?,?)", alias_row)
                if new_chunks:
                    for chunk in new_chunks:
                        db.execute(
                            "INSERT OR IGNORE INTO chunks VALUES(" + ",".join("?" for _ in range(26)) + ")",
                            content_builder.chunk_row(chunk, build_id),
                        )
                        for eid in chunk.entity_ids:
                            db.execute(
                                "INSERT OR IGNORE INTO chunk_entities VALUES(?,?,?,?,?,?)",
                                (build_id, chunk.chunk_id, eid, "explicit_entry_owner", eid, 1.0),
                            )
                if kind == "detail" and new_enrichments:
                    for row in new_enrichments:
                        db.execute(
                            "INSERT OR REPLACE INTO entry_enrichments VALUES (?, ?, ?, ?, ?)",
                            (
                                row["entity_id"],
                                build_id,
                                row["section"]["kind"],
                                json.dumps(row["section"], ensure_ascii=False),
                                "local_only",
                            ),
                        )
                if new_entities or new_chunks:
                    lexical = load_lexical_config(ROOT / "config/rag/lexical.toml")
                    build_fts_index(
                        db,
                        lexical.selected_candidate,
                        lexicon=aliases_lexicon(db, build_id=build_id),
                        index_title=lexical.index_title,
                    )
                db.commit()
                counts = {table: db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] for table in content_builder.tables(db)}

            previous = content_builder.load(repo.database_path.parent / "build-manifest.json")
            manifest = {k: v for k, v in previous.items() if k not in ("manifest_sha256", "database_sha256")}
            manifest.update(
                build_id=build_id,
                database_path=f"{build_id}/knowledge.sqlite3",
                counts={**manifest["counts"], **counts},
                options={**manifest["options"], "v024_projection": seed},
            )
            if kind == "detail":
                retrieval = manifests[0]
                manifest["rag_baseline"] = {
                    **manifest["rag_baseline"],
                    "build_id": rag_id,
                    "database_sha256": retrieval["database_sha256"],
                    "manifest_sha256": retrieval["manifest_sha256"],
                    "build_manifest_sha256": content_builder.file_hash(output_dir / "rag" / rag_id / "build-manifest.json"),
                }
                with closing(sqlite3.connect(database)) as db:
                    hashes = {
                        table: digest(sorted(db.execute(f'SELECT * FROM "{table}"').fetchall(), key=str))
                        for table in content_builder.tables(db)
                    }
                quality = content_builder.load(repo.database_path.parent / "reports/data-quality.json")
                quality.update(build_id=build_id, counts=manifest["counts"], table_hashes=hashes, rag_baseline=manifest["rag_baseline"])
                qpath = directory / "reports/data-quality.json"
                content_builder.dump(qpath, quality)
                manifest.update(
                    table_hashes=hashes,
                    quality_report_path=f"{build_id}/reports/data-quality.json",
                    quality_report_sha256=content_builder.file_hash(qpath),
                )
            manifest = content_builder.finalize(database, manifest, 1 if kind == "rag" else 2)
            content_builder.dump(
                directory / "build-manifest.json",
                manifest_type.model_validate(manifest).model_dump(mode="json", exclude_none=kind == "detail"),
            )
            manifests.append(manifest)

        content_builder.dump(
            output_dir / "rag/current-manifest.json",
            {
                "schema_version": 1,
                "active_build_id": rag_id,
                "build_manifest_path": f"{rag_id}/build-manifest.json",
                **{k: manifests[0][k] for k in ("database_path", "database_sha256", "manifest_sha256")},
            },
        )
        activate_detail_build(output_dir / "detail", detail_id)
        prepare_catalog(output_dir / "detail", detail=True)
        prepare_search(output_dir / "rag")
        return rag_id, detail_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/rag/v0.2.4-candidate")
    parser.add_argument("--vanilla-baseline", type=Path, default=ROOT / "artifacts/rag/v0.2.3-acceptance/eldenring-candidate")
    parser.add_argument("--convergence-baseline", type=Path, default=ROOT / "artifacts/rag/v0.2.3-acceptance/convergence-candidate")
    parser.add_argument("--convergence-archive", type=Path, default=ROOT / "artifacts/rag/_compressed-data-2026-11-12/convergence-raw-20261025.zip")
    parser.add_argument("--runtime-manifest", type=Path, default=Path(r"D:\Tools\elden-rag\p2_3-onnx-fp32\runtime-manifest.json"))
    parser.add_argument("--skip-convergence-rebuild", action="store_true")
    args = parser.parse_args()

    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)

    # 1. Rebuild Convergence canonical candidate with Phase 1.1, 1.2, and Phase 2 (27 classes)
    conv_stage = out / "convergence-stage"
    raw_dir = _extract_convergence_raw(args.convergence_archive.resolve(), out / "_raw_convergence")
    if not args.skip_convergence_rebuild or not (conv_stage / "dataset.json").is_file():
        if conv_stage.exists():
            shutil.rmtree(conv_stage)
        print(json.dumps({"phase": "convergence_canonical_start", "raw": str(raw_dir)}), flush=True)
        conv_builder.build(raw_dir, conv_stage, ROOT)

    # 2. Build Vanilla 12 starting classes
    with DetailReadOnlyRepository.open_current(args.vanilla_baseline / "detail") as v_repo:
        v_existing_dicts = list(v_repo.iter_entities())
        v_db_path = v_repo.database_path
    v_class_entities, v_class_docs, v_class_enrichments = build_vanilla_starting_classes(
        ROOT / "data/sources/eldenring-local-params/regulation-bin",
        ROOT / "data/sources/eldenring-local-game/zhocn",
        v_existing_dicts,
    )
    chunk_cfg = ChunkingConfig.from_toml(ROOT / "config/rag/chunking.toml")
    v_doc_version = "sha256:" + digest([d.model_dump(mode="json") for d in v_class_docs])
    v_class_chunks = ChunkBuilder(config=chunk_cfg, data_version=v_doc_version).build(v_class_docs)
    v_linked_chunks = EntityLinker(v_class_entities).build(v_class_chunks.chunks, build_id=v_class_chunks.report.build_id)

    # 3. Compute symmetric Vanilla <-> Convergence diff
    with DetailReadOnlyRepository.open_current(conv_stage / "detail") as c_repo:
        c_db_path = c_repo.database_path
    v_ents_for_diff = load_entities_from_sqlite(v_db_path) + [
        load_entities_from_sqlite(v_db_path)[0].__class__(
            entity_id=e.entity_id,
            entity_type=e.entity_type,
            name_zh=e.name_zh,
            name_en=e.name_en,
            description=e.description,
            identity_id=e.identity_id,
            identity_primary=e.identity_primary,
            game_id=e.game_id,
        )
        for e in v_class_entities
    ]
    c_ents_for_diff = load_entities_from_sqlite(c_db_path)
    v_tables = load_param_tables(
        ROOT / "data/sources/eldenring-local-params/extracted",
        ROOT / "data/sources/eldenring-local-params/regulation-bin",
    )
    c_tables = load_param_tables(raw_dir / "decoded/regulation-bin")
    c_diff_enrichments, v_diff_enrichments, diff_report = compare_datasets(
        v_ents_for_diff, c_ents_for_diff, vanilla_tables=v_tables, mod_tables=c_tables
    )
    print(json.dumps({"phase": "dataset_diff_computed", **diff_report}, ensure_ascii=False), flush=True)

    # 4. Finalize both aligned RAG + Detail candidates
    v_out = out / "eldenring"
    c_out = out / "convergence"
    for d in (v_out, c_out):
        if d.exists():
            shutil.rmtree(d)

    v_rag_id, v_detail_id = _project_pair(
        args.vanilla_baseline / "rag",
        args.vanilla_baseline / "detail",
        v_out,
        tag="v0.2.4-eldenring",
        new_entities=v_class_entities,
        new_chunks=list(v_linked_chunks.chunks),
        new_enrichments=[*v_class_enrichments, *v_diff_enrichments],
    )
    c_rag_id, c_detail_id = _project_pair(
        conv_stage / "rag",
        conv_stage / "detail",
        c_out,
        tag="v0.2.4-convergence",
        new_enrichments=c_diff_enrichments,
    )

    # 5. Build vectors reusing exact unchanged texts from v0.2.3
    v_vec = _build_vectors(
        v_out / "rag",
        source_rag_root=args.vanilla_baseline / "rag",
        runtime_manifest=args.runtime_manifest,
        plan_id="v024-eldenring",
    )
    c_vec = _build_vectors(
        c_out / "rag",
        source_rag_root=args.convergence_baseline / "rag",
        runtime_manifest=args.runtime_manifest,
        plan_id="v024-convergence",
    )

    # 6. Smoke verify both candidates end-to-end
    checks: dict[str, object] = {}
    with DetailReadOnlyRepository.open_current(v_out / "detail") as v_det:
        cat = CatalogService(v_det)
        try:
            checks["vanilla_catalog_total"] = cat.browse(CatalogQuery(limit=1))["total"]
            checks["vanilla_classes"] = cat.browse(CatalogQuery(types=["class"], limit=20))["total"]
            detail_3010 = EntryDetailService(SearchService(v_det)).get_detail("er:class:3010")
            checks["vanilla_class_3010"] = detail_3010.entry.name_zh
        finally:
            cat.close()
    with DetailReadOnlyRepository.open_current(c_out / "detail") as c_det:
        cat = CatalogService(c_det)
        try:
            checks["convergence_catalog_total"] = cat.browse(CatalogQuery(limit=1))["total"]
            checks["convergence_classes"] = cat.browse(CatalogQuery(types=["class"], limit=30))["total"]
            checks["convergence_changed_total"] = cat.browse(CatalogQuery(mod_diff="changed", limit=1))["total"]
            checks["convergence_orphan_check"] = cat.browse(CatalogQuery(query="优质习武修士火纹刀"))["total"]
            detail_3007 = EntryDetailService(SearchService(c_det)).get_detail("er:class:3007")
            checks["convergence_class_3007"] = detail_3007.entry.name_zh
            detail_claymore = EntryDetailService(SearchService(c_det)).get_detail("er:weapon:3180000")
            checks["convergence_claymore_affinities"] = len(detail_claymore.weapon_affinities.variants) if detail_claymore.weapon_affinities else 0
            checks["convergence_claymore_diff"] = any(s.kind == "dataset_diff" for s in detail_claymore.sections)
        finally:
            cat.close()

    summary = {
        "eldenring": {
            "rag_build_id": v_rag_id,
            "detail_build_id": v_detail_id,
            "rag_db_bytes": (v_out / "rag" / v_rag_id / "knowledge.sqlite3").stat().st_size,
            "detail_db_bytes": (v_out / "detail" / v_detail_id / "knowledge.sqlite3").stat().st_size,
            "vectors": v_vec,
        },
        "convergence": {
            "rag_build_id": c_rag_id,
            "detail_build_id": c_detail_id,
            "rag_db_bytes": (c_out / "rag" / c_rag_id / "knowledge.sqlite3").stat().st_size,
            "detail_db_bytes": (c_out / "detail" / c_detail_id / "knowledge.sqlite3").stat().st_size,
            "vectors": c_vec,
        },
        "diff_report": diff_report,
        "checks": checks,
    }
    (out / "v024-build-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()

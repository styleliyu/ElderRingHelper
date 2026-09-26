"""Build an immutable quest-only addition to a verified private detail database.

Never selects the output as current. Existing business rows are preserved except
for build_id; the active RAG database supplies the entity/reference contract.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from contextlib import closing
from types import SimpleNamespace

from audit_detail_compatibility import (
    compare_tables, file_hash, open_build, quest_references, quoted, table_names,
)
from elden_rag.ingest.quest_detail import QuestDetailImporter
from elden_rag.storage import detail_builder
from elden_rag.storage.detail_builder import DetailDataQualityReport, DetailSQLiteBuildManifest
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.sqlite_builder import _SourceCatalog, _canonical


QUEST_TABLES = (
    "questlines", "questline_characters", "quest_stages", "quest_transitions",
    "quest_dialogue_links", "quest_search_documents",
)


def digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_canonical(value) + "\n", encoding="utf-8", newline="\n")


def build_overlay(rag_dir: Path, detail_dir: Path, quest_root: Path, output: Path) -> Path:
    rm, rag = open_build(rag_dir)
    dm, original = open_build(detail_dir)
    try:
        # Validate the inherited report and embedded manifest before reusing data.
        quality_path = detail_dir / "reports/data-quality.json"
        if file_hash(quality_path) != dm["quality_report_sha256"]:
            raise ValueError("Baseline quality report hash mismatch")
        quality = DetailDataQualityReport.model_validate_json(quality_path.read_text(encoding="utf-8"))
        with DetailReadOnlyRepository.open_manifest(detail_dir / "build-manifest.json"):
            pass
        if set(QUEST_TABLES) & table_names(original):
            raise ValueError("Expected a pre-quest baseline; refusing to overwrite quest tables")
        entities = tuple(SimpleNamespace(entity_id=r[0], entity_type=r[1])
                         for r in rag.execute("select entity_id,entity_type from entities"))
        documents = {d for r in rag.execute("select document_ids_json from chunks") for d in json.loads(r[0])}
        quest = QuestDetailImporter(quest_root, required=True).load(entities=entities, document_ids=documents)
        report = quest.quality_report or {}
        if report.get("unmapped", {}).get("branch_candidates") != 0:
            raise ValueError("Unresolved or missing branch review gate")
        if report.get("counts", {}).get("questlines") != 41:
            raise ValueError("Expected the reviewed 41-quest projection")
        schema = Path(detail_builder.__file__).with_name("schema_v2.sql").read_text(encoding="utf-8")
        with closing(sqlite3.connect(":memory:")) as template:
            template.executescript(schema)
            ddl = [r[0] for r in template.execute(
                "select sql from sqlite_master where tbl_name in (" + ",".join("?" for _ in QUEST_TABLES)
                + ") and sql is not null order by case type when 'table' then 0 else 1 end,rowid", QUEST_TABLES)]
        provenance = {"version": 1, "detail_database_sha256": dm["database_sha256"],
                      "rag_database_sha256": rm["database_sha256"], "quest": quest.input_manifest,
                      "quest_ddl_sha256": digest(ddl)}
        build_id = "p5-" + digest(provenance)[:16]
        output.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".quest-overlay-", dir=output) as temporary:
            staging = Path(temporary)
            database = staging / "knowledge.sqlite3"
            shutil.copyfile(detail_dir / "knowledge.sqlite3", database)
            with closing(sqlite3.connect(database)) as db:
                db.execute("pragma foreign_keys=off")
                for table in sorted(table_names(db)):
                    if "build_id" in [r[1] for r in db.execute("pragma table_info(" + quoted(table) + ")")]:
                        db.execute("update " + quoted(table) + " set build_id=?", (build_id,))
                for statement in ddl:
                    db.execute(statement)
                rows = {}
                detail_builder.DetailSQLiteBuilder._add_quest_rows(rows, build_id, quest)
                for table, values in rows.items():
                    if values:
                        db.executemany("insert into " + quoted(table) + " values ("
                                       + ",".join("?" for _ in values[0]) + ")", values)
                catalog = _SourceCatalog(build_id)
                detail_builder.DetailSQLiteBuilder._register_quest_sources(quest, catalog)
                for row in catalog.rows.values():
                    existing = db.execute("select * from sources where source_key=?", (row[0],)).fetchone()
                    if existing is not None and existing != row:
                        raise ValueError("Quest source collides with inherited source")
                    if existing is None:
                        db.execute("insert into sources values (" + ",".join("?" for _ in row) + ")", row)
                differences = compare_tables(original, db)
                unexpected = [name for name, change in differences.items()
                              if name not in (*QUEST_TABLES, "sources") and change["status"] != "equal"]
                if unexpected:
                    raise ValueError("Non-quest data changed: " + str(unexpected))
                source_change = differences["sources"]
                if source_change.get("removed", 0) or source_change.get("modified", 0):
                    raise ValueError("Inherited sources changed")
                references = quest_references(db, rag)
                if any(group["missing"] for group in references.values()):
                    raise ValueError("Quest references do not match active RAG")
                counts = dict(dm["counts"])
                hashes = {}
                for table in sorted(table_names(db)):
                    values = list(db.execute("select * from " + quoted(table)))
                    values.sort(key=lambda row: tuple("" if v is None else str(v) for v in row))
                    counts[table] = len(values)
                    hashes[table] = digest(values)
                baseline = {"build_id": rm["build_id"], "database_sha256": rm["database_sha256"],
                            "manifest_sha256": rm["manifest_sha256"],
                            "build_manifest_sha256": file_hash(rag_dir / "build-manifest.json"),
                            "chunk_count": rm["counts"]["chunks"]}
                q = quality.model_dump(mode="json")
                q.update(build_id=build_id, counts=counts, table_hashes=hashes, rag_baseline=baseline,
                         quest={"enabled": True, "counts": report["counts"], "review": report.get("branch_review_counts"),
                                "script_verification": "unverified", "overlay": provenance,
                                "references": references, "non_quest_rows_preserved": True})
                q["checks"] = [*q["checks"], "quest_overlay_preserves_non_quest_rows", "quest_references_match_active_rag"]
                write_json(staging / "reports/data-quality.json", DetailDataQualityReport.model_validate(q).model_dump(mode="json"))
                manifest = {k: v for k, v in dm.items() if k not in ("database_sha256", "manifest_sha256")}
                manifest.update(build_id=build_id, database_path=f"{build_id}/knowledge.sqlite3",
                                quality_report_path=f"{build_id}/reports/data-quality.json",
                                quality_report_sha256=file_hash(staging / "reports/data-quality.json"),
                                schema_sql_sha256=digest([r[0] for r in db.execute(
                                    "select sql from sqlite_master where sql is not null order by name")]),
                                counts=counts, table_hashes=hashes, rag_baseline=baseline,
                                quest_input_manifest=quest.input_manifest,
                                source_artifacts=[*dm["source_artifacts"], *quest.source_artifacts])
                manifest["options"] = {**dm["options"], "quest_enabled": True, "quest_search_enabled": True,
                                       "quest_search_projection_version": detail_builder.QUEST_SEARCH_PROJECTION_VERSION,
                                       "quest_overlay": provenance, "inherited_detail_build_id": dm["build_id"]}
                semantic_hash = digest(manifest)
                db.execute("delete from build_manifest")
                db.execute("insert into build_manifest values (?,2,?,?)", (build_id, semantic_hash, _canonical(manifest)))
                if db.execute("pragma foreign_key_check").fetchall():
                    raise ValueError("Overlay foreign key check failed")
                if db.execute("pragma integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Overlay integrity check failed")
                db.commit()
            manifest.update(database_sha256=file_hash(database), manifest_sha256=semantic_hash)
            write_json(staging / "build-manifest.json", DetailSQLiteBuildManifest.model_validate(manifest).model_dump(mode="json", exclude_none=True))
            write_json(staging / "reports/compatibility.json", differences)
            destination = output / build_id
            if destination.exists():
                if any(file_hash(destination / rel) != file_hash(staging / rel) for rel in
                       ("knowledge.sqlite3", "build-manifest.json", "reports/data-quality.json")):
                    raise ValueError("Immutable candidate already exists with different content")
            else:
                os.replace(staging, destination)
            with DetailReadOnlyRepository.open_manifest(destination / "build-manifest.json") as repository:
                if repository.counts()["quest_stages"] != 404:
                    raise ValueError("Candidate repository validation failed")
            return destination
    finally:
        rag.close()
        original.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("rag-dir", "detail-dir", "quest-root", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(build_overlay(args.rag_dir, args.detail_dir, args.quest_root, args.output))


if __name__ == "__main__":
    main()

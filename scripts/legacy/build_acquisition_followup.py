"""Build an aligned private RAG/detail pair with reviewed acquisition updates."""

from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3

from build_content_candidate import columns, dump, file_hash, finalize, load, tables
from rebind_detail_candidate import table_hashes
from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.domain.p0 import Entity, QuestFieldEvidence, QuestRewardRef, SourceRef, TextDocument
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.content_projection import digest
from elden_rag.ingest.convergence_sources import guide_acquisitions
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.detail_builder import DetailSQLiteBuildManifest, activate_detail_build
from elden_rag.storage.sqlite_builder import SQLiteBuildManifest, SQLiteBuilder, _json
from elden_rag.storage.vector_store import NumpyVectorStore, P22NumpyVectorIndexBuilder

ROOT = Path(__file__).resolve().parents[1]


def original_review(db: sqlite3.Connection, review: dict, is_detail: bool) -> dict:
    for row in review["records"]:
        original = db.execute(
            "SELECT local_param_row_id, source_refs_json FROM acquisitions WHERE acquisition_id=? AND entity_id=?",
            (row["id"], row["entity_id"]),
        ).fetchone()
        if not original or original[0] != row["game_row"]:
            raise ValueError(f"reviewed acquisition source mismatch: {row['id']}")
        ref = SourceRef(source_id=f"acquisition_review:{row['entity_id']}", kind="fact",
                        path=row["source"], revision="review-2026-11-25", captured_at="2026-11-25",
                        game_version=None, license="project-authored summary", usage_restrictions="guide corroboration")
        refs = [*json.loads(original[1]), ref.model_dump(mode="json")]
        stage = row.get("stage")
        conditions = [{"summary_zh": row["instruction"]}]
        if not stage:
            conditions.insert(0, {"summary_zh": review["route"], "entity_id": "er:place:350000"})
        db.execute(
            """UPDATE acquisitions SET region=?, location=?, acquisition_type=?, source_entity_id=?,
                earliest_stage=?, prerequisites_json=?, source_refs_json=? WHERE acquisition_id=?""",
            (review["region"], row.get("location", review["location"]), row["kind"], row.get("actor"),
             stage, _json(conditions), _json(refs), row["id"]),
        )
        if not (stage and is_detail):
            continue
        stage_row = db.execute("SELECT rewards_json FROM quest_stages WHERE stage_id=?", (stage,)).fetchone()
        if not stage_row:
            raise ValueError(f"missing reviewed quest stage: {stage}")
        rewards = json.loads(stage_row[0])
        for entity_id, amount in ((row["entity_id"], 1), ("er:goods:3311", 5)):
            name_zh, name_en = db.execute(
                "SELECT name_zh, name_en FROM entities WHERE entity_id=?", (entity_id,)
            ).fetchone()
            token = stage.removeprefix("er:quest:") + ":" + entity_id.removeprefix("er:")
            reward = QuestRewardRef(
                reward_ref_id=f"er:quest-reward:{token}", mapping_status="mapped", entity_id=entity_id,
                name_zh=name_zh, name_en=name_en, amount=amount,
                field_evidence=tuple(
                    QuestFieldEvidence(evidence_id=f"er:quest-evidence:{token}:{field}", field_path=field,
                                       level="guide", source_refs=(ref,))
                    for field in ("mapping_status", "entity_id", "name_zh", "name_en", "amount")
                ),
            )
            if any(value.get("entity_id") == entity_id for value in rewards):
                raise ValueError(f"quest stage already has reward: {entity_id}")
            rewards.append(reward.model_dump(mode="json"))
        db.execute("UPDATE quest_stages SET rewards_json=? WHERE stage_id=?", (_json(rewards), stage))
    return {"reviewed_acquisitions": [row["entity_id"] for row in review["records"]]}


def mod_review(guide_root: Path) -> tuple[list, list]:
    with (guide_root / "p0/entities.jsonl").open(encoding="utf-8") as stream:
        entities = [Entity.model_validate_json(line) for line in stream]
    with (guide_root / "normalized/documents.jsonl").open(encoding="utf-8") as stream:
        documents = [TextDocument.model_validate_json(line) for line in stream]
    return guide_acquisitions(entities, documents)


def apply_mod(db: sqlite3.Connection, guide_rows: list, build_id: str) -> dict:
    changes = {"new_guides": [], "refreshed_guides": 0}
    for row in guide_rows:
        old = db.execute("SELECT entity_id FROM acquisitions WHERE acquisition_id=?", (row.acquisition_id,)).fetchone()
        if old and old[0] != row.entity_id:
            raise ValueError(f"unexpected guide binding: {row.acquisition_id}")
        if old:
            db.execute("UPDATE acquisitions SET prerequisites_json=? WHERE acquisition_id=?",
                       (_json(row.prerequisites), row.acquisition_id))
            changes["refreshed_guides"] += 1
        else:
            db.execute("INSERT INTO acquisitions VALUES (" + ",".join("?" for _ in range(17)) + ")",
                       SQLiteBuilder._acquisition_row(build_id, row))
            changes["new_guides"].append(row.acquisition_id)
    return changes


def build(rag_root: Path, detail_root: Path, output: Path, guides: Path | None) -> None:
    require_ignored(output.resolve() / "review-report.json", ROOT)
    if output.exists():
        raise FileExistsError("choose a new candidate directory")
    guide_rows, issues = mod_review(guides) if guides else ([], [])
    review = None if guides else load(ROOT / "config/acquisition_followup.json")
    seed = {"builder": file_hash(Path(__file__)),
            "review": digest(review if review else [row.model_dump(mode="json") for row in guide_rows])}
    baseline = None
    for kind, repo_class, manifest_class in (
        ("rag", ReadOnlyRepository, SQLiteBuildManifest),
        ("detail", DetailReadOnlyRepository, DetailSQLiteBuildManifest),
    ):
        root = rag_root if kind == "rag" else detail_root
        with repo_class.open_current(root) as source:
            previous = load(source.database_path.parent / "build-manifest.json")
            manifest = {key: value for key, value in previous.items() if key not in {"manifest_sha256", "database_sha256"}}
            provenance = {**seed, "source_database": previous["database_sha256"]}
            build_id = previous["build_id"][:3] + digest({**provenance, "baseline": baseline})[:16]
            target = output / kind
            directory = target / build_id
            directory.mkdir(parents=True)
            database = directory / "knowledge.sqlite3"
            shutil.copyfile(source.database_path, database)
            with closing(sqlite3.connect(database)) as db:
                for table in tables(db):
                    if "build_id" in columns(db, table):
                        db.execute(f'UPDATE "{table}" SET build_id=?', (build_id,))
                report = apply_mod(db, guide_rows, build_id) if guides else original_review(db, review, kind == "detail")
                db.commit()
                acquisitions = db.execute("SELECT count(*) FROM acquisitions").fetchone()[0]
                if kind == "detail":
                    _, hashes = table_hashes(db)
            manifest.update(build_id=build_id, database_path=f"{build_id}/knowledge.sqlite3",
                            counts={**manifest["counts"], "acquisitions": acquisitions},
                            options={**manifest["options"], "acquisition_followup": provenance})
            if kind == "detail":
                quality = load(source.database_path.parent / "reports/data-quality.json")
                quality.update(build_id=build_id, counts=manifest["counts"], table_hashes=hashes, rag_baseline=baseline)
                report_path = directory / "reports/data-quality.json"
                dump(report_path, quality)
                manifest.update(quality_report_path=f"{build_id}/reports/data-quality.json", table_hashes=hashes,
                                quality_report_sha256=file_hash(report_path), rag_baseline=baseline)
                manifest["options"]["base_build_id"] = baseline["build_id"]
            manifest = finalize(database, manifest, previous["schema_version"])
            manifest_path = directory / "build-manifest.json"
            dump(manifest_path, manifest_class.model_validate(manifest).model_dump(mode="json", exclude_none=True))
            if kind == "rag":
                pointer = load(root / "current-manifest.json")
                pointer.update({key: manifest[key] for key in pointer if key in manifest})
                pointer.update(active_build_id=build_id, build_manifest_path=f"{build_id}/build-manifest.json")
                dump(target / "current-manifest.json", pointer)
                baseline = {key: manifest[key] for key in ("build_id", "database_sha256", "manifest_sha256")}
                baseline.update(build_manifest_sha256=file_hash(manifest_path), chunk_count=manifest["counts"]["chunks"])
                with (ReadOnlyRepository.open_current(target) as candidate,
                      NumpyVectorStore.open(source.database_path.parent / "hybrid/vector-manifest.json") as old):
                    chunks = sorted(candidate.iter_chunks(), key=lambda row: row["chunk_id"])
                    if tuple(row["chunk_id"] for row in chunks) != old.chunk_ids:
                        raise ValueError("retrieval text changed, existing vectors cannot be reused")
                    index = old.manifest
                    vector = directory / "hybrid"
                    P22NumpyVectorIndexBuilder(
                        vectors_path=vector / "vectors.npy", sidecar_path=vector / "sidecar.json",
                        manifest_path=vector / "vector-manifest.json", plan_id=index["plan_id"], build_id=build_id,
                        chunk_schema_sha256=index["chunk_schema_sha256"],
                        candidate=EmbeddingCandidate.from_mapping(index["candidate"]),
                        protocol=EmbeddingProtocol.from_mapping(index["protocol"]),
                        query_instruction_mode=index["query_instruction_mode"], vector_top_k=index["vector_top_k"],
                        database_sha256=manifest["database_sha256"],
                        selection={**index["selection"], "encoded": 0, "reused_exact_inputs": len(chunks)},
                    ).build(chunks, old.vectors, entities={row["entity_id"]: row for row in candidate.iter_entities()})
                prepare_search(target)
            else:
                activate_detail_build(target, build_id)
                prepare_catalog(target, detail=True)
            print(kind, build_id, flush=True)
    dump(output / "review-report.json", {**report, "remaining_guide_issues": issues})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rag", required=True, type=Path)
    parser.add_argument("--detail", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--guides", type=Path, help="private Mod normalized data directory")
    args = parser.parse_args()
    build(args.rag, args.detail, args.output, args.guides)

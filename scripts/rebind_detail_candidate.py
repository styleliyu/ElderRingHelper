"""Bind a private detail candidate to an equivalent retrieval projection.

Creates an immutable candidate only, never a current pointer. Data completeness
and activation are separate gates. Both inputs must retain identical chunks and
chunk/entity links; existing retrieval entity names/types and sources must stay
available in detail. No business row may change during rebinding.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from audit_detail_compatibility import (
    compare_tables, file_hash, open_build, quest_references, quoted, table_names,
    table_snapshot,
)
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.storage.detail_builder import DetailDataQualityReport, DetailSQLiteBuildManifest
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.sqlite_builder import _canonical


def digest(value: object) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_canonical(value) + "\n", encoding="utf-8", newline="\n")


def verify_contract(rag: sqlite3.Connection, detail: sqlite3.Connection) -> dict:
    for table in ("chunks", "chunk_entities"):
        a, b = table_snapshot(rag, table), table_snapshot(detail, table)
        if a["columns"] != b["columns"] or a["sha256"] != b["sha256"]:
            raise ValueError("Retrieval projection differs: " + table)
    identity = "entity_id,entity_type,name_zh,name_en"
    base_entities = set(rag.execute("select " + identity + " from entities"))
    detail_entities = set(detail.execute("select " + identity + " from entities"))
    if not base_entities <= detail_entities:
        raise ValueError("Retrieval entity identity is missing or changed")
    base_sources = table_snapshot(rag, "sources")
    detail_sources = table_snapshot(detail, "sources")
    if (base_sources["columns"] != detail_sources["columns"]
            or base_sources["row_hashes"] - detail_sources["row_hashes"]):
        raise ValueError("Retrieval source is missing or changed")
    references = quest_references(detail, rag)
    if "present" not in references and any(group["missing"] for group in references.values()):
        raise ValueError("Quest references do not match selected retrieval")
    return {"retrieval_projection_equal": True, "retrieval_entities_preserved": len(base_entities),
            "retrieval_sources_preserved": base_sources["count"], "quest_references": references}


def table_hashes(db: sqlite3.Connection) -> tuple[dict, dict]:
    counts, hashes = {}, {}
    for table in sorted(table_names(db)):
        values = list(db.execute("select * from " + quoted(table)))
        values.sort(key=lambda row: tuple("" if v is None else str(v) for v in row))
        counts[table], hashes[table] = len(values), digest(values)
    return counts, hashes


def rebind(rag_dir: Path, detail_dir: Path, output: Path) -> Path:
    project = Path(__file__).resolve().parents[1]
    require_ignored(output.resolve() / "candidate.json", project)
    with closing(open_build(rag_dir)[1]) as rag, closing(open_build(detail_dir)[1]) as original:
        rm = json.loads((rag_dir / "build-manifest.json").read_text(encoding="utf-8"))
        dm = json.loads((detail_dir / "build-manifest.json").read_text(encoding="utf-8"))
        quality_path = detail_dir / "reports/data-quality.json"
        if file_hash(quality_path) != dm["quality_report_sha256"]:
            raise ValueError("Detail quality report hash mismatch")
        quality = DetailDataQualityReport.model_validate_json(quality_path.read_text(encoding="utf-8"))
        with DetailReadOnlyRepository.open_manifest(detail_dir / "build-manifest.json"):
            pass
        counts, hashes = table_hashes(original)
        if hashes != dm["table_hashes"] or hashes != quality.table_hashes:
            raise ValueError("Detail table hashes differ from input manifests")
        if quality.rag_baseline != dm["rag_baseline"] or quality.build_id != dm["build_id"]:
            raise ValueError("Detail quality report belongs to another baseline")
        checks = verify_contract(rag, original)
        for db in (rag, original):
            if db.execute("pragma integrity_check").fetchone()[0] != "ok" or db.execute("pragma foreign_key_check").fetchall():
                raise ValueError("Input SQLite integrity check failed")
        provenance = {"version": 1, "input_detail_build_id": dm["build_id"],
                      "input_detail_sha256": dm["database_sha256"],
                      "rag_sha256": rm["database_sha256"],
                      "rag_manifest_sha256": file_hash(rag_dir / "build-manifest.json"),
                      "builder_sha256": file_hash(Path(__file__)), "checks": checks}
        build_id = "p5-" + digest(provenance)[:16]
        destination = output / build_id
        if destination.exists():
            raise ValueError("Candidate already exists; refusing overwrite")
        output.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".detail-rebind-", dir=output) as temporary:
            staging = Path(temporary) / build_id
            staging.mkdir()
            database = staging / "knowledge.sqlite3"
            shutil.copyfile(detail_dir / "knowledge.sqlite3", database)
            with closing(sqlite3.connect(database)) as db:
                for table in sorted(table_names(db)):
                    if "build_id" in [r[1] for r in db.execute("pragma table_info(" + quoted(table) + ")")]:
                        db.execute("update " + quoted(table) + " set build_id=?", (build_id,))
                differences = compare_tables(original, db)
                if any(value["status"] != "equal" for value in differences.values()):
                    raise ValueError("Rebinding changed detail business rows")
                counts, hashes = table_hashes(db)
                baseline = {"build_id": rm["build_id"], "database_sha256": rm["database_sha256"],
                            "manifest_sha256": rm["manifest_sha256"],
                            "build_manifest_sha256": provenance["rag_manifest_sha256"],
                            "chunk_count": rm["counts"]["chunks"]}
                q = quality.model_dump(mode="json")
                q.update(build_id=build_id, table_hashes=hashes, rag_baseline=baseline)
                q["checks"] += ["retrieval_rebind_contract", "rebind_preserves_all_detail_rows"]
                write_json(staging / "reports/data-quality.json", DetailDataQualityReport.model_validate(q).model_dump(mode="json"))
                manifest = {k: v for k, v in dm.items() if k not in {"database_sha256", "manifest_sha256"}}
                manifest.update(build_id=build_id, database_path=f"{build_id}/knowledge.sqlite3",
                                quality_report_path=f"{build_id}/reports/data-quality.json",
                                quality_report_sha256=file_hash(staging / "reports/data-quality.json"),
                                table_hashes=hashes, rag_baseline=baseline)
                manifest["options"] = {**dm["options"], "base_build_id": rm["build_id"], "rag_rebind": provenance}
                semantic_hash = digest(manifest)
                db.execute("delete from build_manifest")
                db.execute("insert into build_manifest values (?,2,?,?)", (build_id, semantic_hash, _canonical(manifest)))
                if db.execute("pragma foreign_key_check").fetchall() or db.execute("pragma integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Candidate SQLite integrity failure")
                db.commit()
            manifest.update(database_sha256=file_hash(database), manifest_sha256=semantic_hash)
            write_json(staging / "build-manifest.json", DetailSQLiteBuildManifest.model_validate(manifest).model_dump(mode="json", exclude_none=True))
            write_json(staging / "reports/compatibility.json", {
                "engineering_gate": "passed", "activation_gate": "not_assessed",
                "activated": False, "checks": checks, "business_tables": differences,
                "input_detail_build_id": dm["build_id"], "build_id": build_id,
            })
            with DetailReadOnlyRepository.open_manifest(staging / "build-manifest.json"):
                pass
            os.replace(staging, destination)
        return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("rag-dir", "detail-dir", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(rebind(args.rag_dir, args.detail_dir, args.output))


if __name__ == "__main__":
    main()

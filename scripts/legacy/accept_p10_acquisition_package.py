"""Accept an isolated P10 acquisition build against the unchanged denominator.

An exit status of 1 with a written report means the coverage gate failed.
Integrity failures raise before a completion report is written.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.evaluation.player_coverage import require_ignored, write_new
from elden_rag.ingest.player_acquisition import file_hash, read_tsv, verify_snapshot
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.ingest.player_local_acquisition import verify_local_snapshot


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_rows(path: Path, records: list[dict]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def selected_database(root: Path) -> tuple[dict, Path]:
    pointer = json.loads((root / "current-manifest.json").read_text(encoding="utf-8"))
    database = (root / pointer["database_path"]).resolve()
    if not database.is_relative_to(root.resolve()) or file_hash(database) != pointer["database_sha256"]:
        raise ValueError("selected database escapes root or differs from manifest")
    return pointer, database


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--detail-root", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, action="append", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--prior-acceptance", type=Path)
    parser.add_argument("--candidate-review", type=Path)
    parser.add_argument("--local-snapshot", type=Path)
    args = parser.parse_args()
    args.package = args.package.resolve()
    args.detail_root = args.detail_root.resolve()
    project = Path(__file__).resolve().parents[1]
    destination = args.destination.resolve()
    require_ignored(destination / "report.json", project)
    if destination.exists():
        raise ValueError("acceptance destination already exists")
    frozen = project / "artifacts/rag/p10/coverage/frozen-v3"
    manifest = json.loads((frozen / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest["outputs"].items():
        if file_hash(frozen / name) != digest:
            raise ValueError(f"frozen output changed: {name}")
    old_root = project / "artifacts/detail-v2"
    old_pointer, old_db = selected_database(old_root)
    new_pointer, new_db = selected_database(args.detail_root)
    original_manifest = json.loads((args.package / "p0/manifest.json").read_text(encoding="utf-8"))
    for name, digest in original_manifest["p10_inputs"]["parameter_inputs"].items():
        path = (project / name).resolve()
        if not path.is_relative_to(project) or file_hash(path) != digest:
            raise ValueError("local parameter input differs from package")
    for name, digest in original_manifest["p10_inputs"]["transformers"].items():
        if file_hash(project / name) != digest:
            raise ValueError("mapping transformer differs from package")
    for name, digest in original_manifest["p10_inputs"].get("priority_inputs", {}).items():
        path = (project / name).resolve()
        if not path.is_relative_to(project) or file_hash(path) != digest:
            raise ValueError("priority target input differs from package")
    for name, digest in original_manifest["p10_inputs"]["recipe_inputs"].items():
        if file_hash(project / "data/sources/detail-structured" / name) != digest:
            raise ValueError(f"recipe input changed: {name}")
    for name, digest in original_manifest["p10_inputs"]["original"].items():
        if file_hash(project / "data/p0" / name) != digest:
            raise ValueError(f"original P0 file changed: {name}")
    for output in original_manifest["outputs"]:
        path = args.package / "p0" / output["path"]
        if file_hash(path) != output["sha256"] or path.stat().st_size != output["bytes"]:
            raise ValueError(f"package output differs from manifest: {output['path']}")
    frozen_inputs = {
        "detail_database": old_db, "detail_pointer": old_root / "current-manifest.json",
        "entities": project / "data/p0/entities.jsonl",
        "source_manifest": project / "data/sources/detail-structured/source_manifest.json",
    }
    for name, path in frozen_inputs.items():
        if file_hash(path) != manifest["inputs"][name]:
            raise ValueError(f"frozen input changed: {name}")
    protected = [old_db, new_db, old_root / "current-manifest.json",
                 args.detail_root / "current-manifest.json", project / "artifacts/rag/current-manifest.json",
                 project / "config/rag/local-full.toml"]
    protected.extend(path for path in (project / "tests/fixtures/synthetic_release").rglob("*") if path.is_file())
    protected_before = {str(path.relative_to(project)): file_hash(path) for path in protected}

    triage = []
    condition_counts: dict = {}
    snapshot_hashes = {}
    imported = {"enemy_drops.tsv", "shop_rows.tsv", "boss_reward_lots.py", "flag_lots.tsv",
                "esd_gifts.tsv", "msb_gated_treasures.tsv", "nearest_grace.tsv", "item_grace_coords.tsv",
                "msb_flag_region.tsv", "merchant_shops.tsv"}
    for snapshot in args.snapshot:
        snapshot = snapshot.resolve()
        source_manifest = verify_snapshot(snapshot)
        snapshot_hashes[str(snapshot.relative_to(project))] = file_hash(snapshot / "manifest.json")
        for record in source_manifest["files"]:
            path = snapshot / record["path"]
            content = path.read_bytes()
            if record.get("git_blob_sha1") and hashlib.sha1(
                f"blob {len(content)}\0".encode() + content
            ).hexdigest() != record["git_blob_sha1"]:
                raise ValueError("source differs from its pinned Git blob")
            rows = read_tsv(path) if path.suffix == ".tsv" else None
            if path.name in {"LICENSE", "PROVENANCE.md"}:
                disposition, reason = "license_review", "pinned license and per-file provenance"
            elif path.name in imported:
                disposition, reason = "partially_imported", "local Param identity checks; exclusions in mapping-issues.jsonl"
            elif path.name == "armor_bundles.py":
                disposition, reason = "excluded", "synthetic randomizer transformation, not a vanilla acquisition"
            else:
                disposition, reason = "audit_only", "candidate placement/condition/identity requires semantic mapping"
            triage.append({"snapshot": str(snapshot.relative_to(project)), "path": record["path"],
                           "sha256": record["sha256"], "bytes": record["bytes"],
                           "rows": len(rows) if rows is not None else None,
                           "disposition": disposition, "reason": reason})
            if path.name == "questline_conditions.tsv":
                condition_counts = dict(Counter(row["cone_completeness"] for row in rows))
    if args.local_snapshot:
        local = args.local_snapshot.resolve()
        local_manifest = verify_local_snapshot(local, project)
        snapshot_hashes[local.relative_to(project).as_posix()] = file_hash(local / "manifest.json")
        for row in local_manifest["files"]:
            triage.append({"snapshot": local.relative_to(project).as_posix(), **row,
                           "disposition": "partially_imported" if row["path"] in {"npc-instances.jsonl", "treasures.jsonl", "event-awards.jsonl"} else "source_audit",
                           "reason": "original archive evidence; scoped targets; trigger conditions unreviewed"})
    expected_snapshots = {value for key, value in original_manifest["p10_inputs"].items()
                          if key.endswith("snapshot_manifest_sha256")}
    if set(snapshot_hashes.values()) != expected_snapshots:
        raise ValueError("source snapshots differ from the package inputs")

    catalog = json.loads((frozen / "catalog.json").read_text(encoding="utf-8"))
    targets = [row for row in catalog if row["entity_type"] not in {"character", "boss", "creature"}]
    target_ids = {row["entity_id"] for row in targets}
    expected = read_rows(args.package / "p0/acquisitions.jsonl")
    expected_by_id = {row["acquisition_id"]: row for row in expected}
    if len(expected_by_id) != len(expected) or {row["entity_id"] for row in expected} - target_ids:
        raise ValueError("duplicate acquisition or unfrozen entity; denominator extension is required")
    projected = defaultdict(list)
    recipe_outputs = set()
    recipe_unlocks = {}
    recipe_ingredients = defaultdict(list)
    projected_ids = set()
    with sqlite3.connect(new_db.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("isolated SQLite integrity check failed")
        for value in db.execute("SELECT * FROM acquisitions"):
            row = dict(value)
            row["source_entity"] = row.pop("source_entity_id")
            expected_row = expected_by_id[row["acquisition_id"]]
            for field in ("requirements", "prerequisites", "source_refs", "source_tags"):
                row[field] = json.loads(row.pop(field + "_json") or "null")
            for field in ("entity_id", "acquisition_type", "location", "region", "source_entity",
                          "requirements", "prerequisites", "earliest_stage", "source_refs", "source_tags"):
                if row[field] != expected_row[field]:
                    raise ValueError(f"source/projection mismatch: {row['acquisition_id']}:{field}")
            if row["is_repeatable"] != expected_row["is_repeatable"]:
                raise ValueError("repeatability changed in projection")
            if row["source_flag_id"] != expected_row["source_flag_id"]:
                raise ValueError("event flag changed in projection")
            projected[row["entity_id"]].append(row)
            projected_ids.add(row["acquisition_id"])
        for row in db.execute("SELECT output_entity_id,unlock_status FROM recipes"):
            recipe_outputs.add(row["output_entity_id"])
            recipe_unlocks[row["output_entity_id"]] = row["unlock_status"]
        for row in db.execute("SELECT * FROM recipe_ingredients"):
            recipe_ingredients[row["target_entity_id"]].append(dict(row))
    if projected_ids != set(expected_by_id) or recipe_outputs - target_ids:
        raise ValueError("acquisition lost or unfrozen recipe output")

    target_rows = []
    for entity in targets:
        entity_id = entity["entity_id"]
        records = projected[entity_id]
        recipe_path = entity_id in recipe_outputs
        has_path = bool(records) or recipe_path
        has_location = any(row["location"] for row in records)
        gaps = ["prerequisites_and_semantic_review_pending"]
        if not has_path:
            gaps.append("no_acquisition_path")
        if not has_location:
            gaps.append("location_not_verified")
        target_rows.append({
            **entity, "acquisition_ids": [row["acquisition_id"] for row in records],
            "has_acquisition_records": bool(records), "has_recipe_path": recipe_path,
            "has_path": has_path, "has_location_text": has_location,
            "has_requirement_text": any(row["requirements"] for row in records) or recipe_path,
            "has_prerequisite_text": any(row["prerequisites"] for row in records),
            "recipe_unlock_status": recipe_unlocks.get(entity_id), "semantic_review": "pending",
            "prerequisites_complete": False, "gaps": gaps,
        })

    api_cases = []
    crafting_api_cases = []
    with DetailReadOnlyRepository.open_current(args.detail_root) as repository:
        service = SearchService(repository)
        with TestClient(create_app(service, detail_enabled=True, mcp_enabled=False, ui_enabled=False)) as client:
            case_ids = set()
            for scope in (False, True):
                for kind in ("merchant", "enemy_drop", "crafting", "quest_reward", "remembrance_exchange", "boss_reward"):
                    candidate = next((row for row in targets if row["is_dlc"] == scope and any(
                        record["acquisition_type"] == kind for record in projected[row["entity_id"]]
                    )), None)
                    if candidate:
                        case_ids.add(candidate["entity_id"])
            case_ids.add(next(row["entity_id"] for row in target_rows if row["has_recipe_path"] and
                              not row["has_acquisition_records"]))
            case_ids.add(next(row["entity_id"] for row in target_rows if not row["has_path"]))
            event_case_ids = set()
            for scope in (False, True):
                for kind in ("pickup", "chest", "enemy_drop", "quest_reward", "boss_reward"):
                    candidate = next((row for row in targets if row["is_dlc"] == scope and any(
                        record["acquisition_id"].startswith("p10-event:") and record["acquisition_type"] == kind
                        for record in projected[row["entity_id"]]
                    )), None)
                    if candidate:
                        event_case_ids.add(candidate["entity_id"])
            case_ids.update(event_case_ids)
            for scope in (False, True):
                for kind in ("unknown", "pickup", "chest", "enemy_drop", "quest_reward"):
                    candidate = next((row for row in targets if row["is_dlc"] == scope and any(
                        record["acquisition_id"].startswith(("p10-placement:", "p10-local:", "p10-local-direct:", "p10-local-replacement:")) and record["acquisition_type"] == kind
                        for record in projected[row["entity_id"]]
                    )), None)
                    if candidate:
                        case_ids.add(candidate["entity_id"])
            for entity_id in ("er:goods:9100", "er:goods:2009004", "er:goods:251", "er:protector:230000"):
                if projected.get(entity_id):
                    case_ids.add(entity_id)
                located_drop = next((row for row in targets if row["is_dlc"] == scope and any(
                    record["acquisition_type"] == "enemy_drop" and record["location"]
                    and expected_by_id[record["acquisition_id"]]["location"].startswith("距赐福")
                    for record in projected[row["entity_id"]]
                )), None)
                if located_drop:
                    case_ids.add(located_drop["entity_id"])
            for entity_id in sorted(case_ids):
                response = client.get(f"/v1/entries/{entity_id}/detail")
                if response.status_code != 200 or response.json()["build_id"] != new_pointer["active_build_id"]:
                    raise ValueError("isolated detail API case failed")
                payload = response.json()
                section = next(item for item in payload["sections"] if item["kind"] == "acquisition")
                output = section["data"]["records"] if section["data"] else []
                if {row["acquisition_id"] for row in output} != {row["acquisition_id"] for row in projected[entity_id]}:
                    raise ValueError("detail API omitted acquisition records")
                for row in output:
                    expected_row = expected_by_id[row["acquisition_id"]]
                    for field in ("requirements", "prerequisites", "earliest_stage", "is_repeatable", "location"):
                        if row[field] != expected_row[field]:
                            raise ValueError("detail API changed a condition or unknown value")
                    if any("path" in ref or "record_ids" in ref for ref in row["source_refs"]):
                        raise ValueError("detail API exposed a private source path or record identifier")
                api_cases.append({"entity_id": entity_id, "is_dlc": next(r["is_dlc"] for r in targets if r["entity_id"] == entity_id),
                                  "records": len(output), "availability": section["availability"],
                                  "event_expansion_case": entity_id in event_case_ids, "status": "passed"})
            for entity_id in sorted(recipe_outputs):
                response = client.get(f"/v1/entries/{entity_id}/crafting?direction=inputs")
                if response.status_code != 200:
                    raise ValueError("crafting API case failed")
                payload = response.json()
                expected_edges = {row["relation_id"]: row for row in recipe_ingredients[entity_id]}
                if {row["relation_id"] for row in payload["links"]} != set(expected_edges) or payload["is_truncated"]:
                    raise ValueError("crafting API omitted material edges")
                for link in payload["links"]:
                    expected_edge = expected_edges[link["relation_id"]]
                    for field in ("quantity", "output_quantity", "source_entity_id", "target_entity_id", "game_version"):
                        if link[field] != expected_edge[field]:
                            raise ValueError("crafting API changed a material quantity or identity")
                    if link["unlock_status"] != recipe_unlocks[entity_id]:
                        raise ValueError("crafting API changed an unlock state")
                crafting_api_cases.append({"entity_id": entity_id, "materials": len(payload["links"]), "status": "passed"})
    with DetailReadOnlyRepository.open_current(old_root) as old:
        rollback_read = old.build_id == manifest["build_id"]
        if not rollback_read or old.counts()["acquisitions"] != 4786:
            raise ValueError("previous selected detail build is not readable")
    if any(file_hash(project / name) != digest for name, digest in protected_before.items()):
        raise ValueError("acceptance changed a protected build, pointer or public asset")

    coverage = {
        "target_count": len(target_rows), "entities_with_records": sum(row["has_acquisition_records"] for row in target_rows),
        "entities_with_path": sum(row["has_path"] for row in target_rows),
        "entities_without_path": sum(not row["has_path"] for row in target_rows),
        "entities_with_location_text": sum(row["has_location_text"] for row in target_rows),
        "entities_with_requirement_text": sum(row["has_requirement_text"] for row in target_rows),
        "entities_with_prerequisite_text": sum(row["has_prerequisite_text"] for row in target_rows),
        "entities_with_complete_prerequisites": sum(row["prerequisites_complete"] for row in target_rows),
        "by_scope": {scope: {"targets": len(rows), "with_path": sum(row["has_path"] for row in rows),
                             "without_path": sum(not row["has_path"] for row in rows)}
                     for scope, rows in (("base", [r for r in target_rows if not r["is_dlc"]]),
                                         ("dlc", [r for r in target_rows if r["is_dlc"]]))},
    }
    report = {
        "status": "incomplete", "task": "P3-T1", "collection_status": "completed_for_selected_pinned_sources",
        "engineering_validation": "passed", "coverage_gate": "failed", "coverage_complete": False,
        "denominator_sha256": manifest["denominator_sha256"], "coverage": coverage,
        "before": {"entities_with_records": 1632, "records": 4786}, "records": len(expected),
        "build_id": new_pointer["active_build_id"], "database_sha256": file_hash(new_db),
        "old_build_id": old_pointer["active_build_id"], "rollback_read": rollback_read,
        "frozen_outputs_unchanged": True, "source_projection_equal": True,
        "protected_inputs_unchanged": True, "protected_hashes": protected_before,
        "snapshots": snapshot_hashes, "collected_file_count": len(triage),
        "condition_cones": condition_counts, "condition_verdicts_imported": 0,
        "api_cases": api_cases, "mapping_issues": len(read_rows(args.package / "mapping-issues.jsonl")),
        "crafting_api_cases": crafting_api_cases,
        "inputs": {str(path.relative_to(project)): file_hash(path) for path in (
            Path(__file__).resolve(), frozen / "manifest.json", args.package / "collection-report.json",
            args.package / "p0/manifest.json", args.detail_root / "current-manifest.json")},
        "limitations": ["presence is not complete semantic review", "unknown conditions are not absence of prerequisites",
                        "no live pointer switch or deployment", "runtime quest tables and master gate were not changed",
                        "data coverage is incomplete; downstream P3 tasks cannot pass their dependency gate"],
    }
    priority_rows = []
    if args.prior_acceptance or args.candidate_review:
        if not args.prior_acceptance or not args.candidate_review:
            raise ValueError("both priority baseline inputs are required")
        prior_report = json.loads((args.prior_acceptance / "report.json").read_text(encoding="utf-8"))
        prior_targets_path = args.prior_acceptance / "targets.jsonl"
        if (file_hash(prior_targets_path) != prior_report["outputs"]["targets.jsonl"]
                or prior_report["denominator_sha256"] != manifest["denominator_sha256"]):
            raise ValueError("priority baseline differs from the frozen target report")
        prior_targets = read_rows(prior_targets_path)
        candidates = [row for row in read_rows(args.candidate_review) if row["disposition"] == "candidate_only"]
        if len(candidates) != 243 or any(row["entity_id"] not in target_ids for row in candidates):
            raise ValueError("priority candidate scope changed")
        prior_manifest = json.loads((args.prior_acceptance.parent / "package-v2/p0/manifest.json").read_text(encoding="utf-8"))
        prior_acq_path = args.prior_acceptance.parent / "package-v2/p0/acquisitions.jsonl"
        prior_output = next(row for row in prior_manifest["outputs"] if row["path"] == "acquisitions.jsonl")
        if file_hash(prior_acq_path) != prior_output["sha256"]:
            raise ValueError("priority acquisition baseline changed")
        old_drops = {row["entity_id"] for row in read_rows(prior_acq_path) if row["acquisition_type"] == "enemy_drop"}
        drop_targets = [row for row in prior_targets if row["has_path"] and not row["has_location_text"]
                        and row["entity_id"] in old_drops]
        if len(drop_targets) != 376:
            raise ValueError("priority drop scope changed")
        current = {row["entity_id"]: row for row in target_rows}
        for group, rows in (("candidate_paths", candidates), ("drop_locations", drop_targets)):
            for prior in rows:
                row = current[prior["entity_id"]]
                satisfied = row["has_path"] if group == "candidate_paths" else row["has_location_text"]
                priority_rows.append({"group": group, "entity_id": row["entity_id"], "name_zh": row["name_zh"],
                                      "name_en": row["name_en"], "has_path": row["has_path"],
                                      "has_location_text": row["has_location_text"],
                                      "presence_status": "present_partial" if satisfied else "missing_evidence",
                                      "semantic_review": "pending", "prerequisites_complete": False,
                                      "acquisition_ids": row["acquisition_ids"],
                                      "remaining_evidence": "full access conditions and semantic review" if satisfied else (
                                          "explicit vanilla award/placement" if group == "candidate_paths" else "physical NPC instance/map/coordinates")})
        report["priority_scope"] = {
            group: {"targets": len(rows), "present_partial": sum(r["presence_status"] == "present_partial" for r in rows),
                    "missing_evidence": sum(r["presence_status"] == "missing_evidence" for r in rows)}
            for group in ("candidate_paths", "drop_locations")
            for rows in ([row for row in priority_rows if row["group"] == group],)
        }
        report["priority_scope_complete"] = False
        report["priority_presence_gate"] = "passed" if all(
            row["presence_status"] == "present_partial" for row in priority_rows) else "failed"
        for path in (args.candidate_review, args.prior_acceptance / "report.json", prior_targets_path, prior_acq_path):
            report["inputs"][path.resolve().relative_to(project).as_posix()] = file_hash(path)
    destination.mkdir(parents=True)
    write_rows(destination / "targets.jsonl", target_rows)
    write_rows(destination / "source-triage.jsonl", triage)
    if priority_rows:
        write_rows(destination / "priority-review.jsonl", priority_rows)
    report["outputs"] = {path.name: file_hash(path) for path in destination.iterdir() if path.is_file()}
    write_new(destination / "report.json", report)
    print(json.dumps({name: report[name] for name in (
        "status", "engineering_validation", "coverage_gate", "build_id", "records", "coverage", "api_cases",
    )}, ensure_ascii=False))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

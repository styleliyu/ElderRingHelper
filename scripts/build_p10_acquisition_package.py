"""Build a new ignored P0 package for P10 acquisition acceptance."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil

from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.domain.p0 import Acquisition, Entity
from elden_rag.ingest.player_acquisition import (
    boss_reward_acquisitions, collect_acquisitions, collect_event_acquisitions, collect_placed_acquisitions,
    file_hash, recipe_acquisitions,
)
from elden_rag.ingest.quest_detail import QuestDetailImporter
from elden_rag.ingest.quest_skeletons import merge_quest_reward_acquisitions
from elden_rag.ingest.quest_sources import normalized_text_sha256
from elden_rag.ingest.recipes import RecipeImporter
from elden_rag.ingest.player_local_acquisition import collect_local_acquisitions


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_rows(path: Path, rows: list[dict]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--quest-root", type=Path, required=True)
    parser.add_argument("--boss-snapshot", type=Path, required=True)
    parser.add_argument("--placement-snapshot", type=Path)
    parser.add_argument("--candidate-review", type=Path)
    parser.add_argument("--prior-targets", type=Path)
    parser.add_argument("--local-snapshot", type=Path)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    destination = args.destination.resolve()
    require_ignored(destination / "p0/manifest.json", project)
    if destination.exists():
        raise ValueError("package destination already exists")
    original = project / "data/p0"
    before = {path.name: file_hash(path) for path in original.iterdir() if path.is_file()}
    original_manifest = json.loads((original / "manifest.json").read_text(encoding="utf-8"))
    for output in original_manifest["outputs"]:
        if before.get(output["path"]) != output["sha256"]:
            raise ValueError(f"original P0 output changed: {output['path']}")
    entities = read_rows(original / "entities.jsonl")
    models = tuple(Entity.model_validate(row) for row in entities)
    config = json.loads((project / "config/p0_sources.json").read_text(encoding="utf-8"))
    regulation_ref = {"source_id": "local_regulation", "captured_at": config["captured_at"],
                      "game_version": config["game_version"], **config["sources"]["local_regulation"]}
    regulation_ref.pop("language", None)
    parameter_paths = [project / "data/sources/eldenring-local-params/regulation-bin" / (name + ".param.xml")
                       for name in ("ShopLineupParam", "EquipMtrlSetParam", "ItemLotParam_enemy", "NpcParam",
                                    "ItemLotParam_map", "BonfireWarpParam")]
    parameter_inputs = {path.relative_to(project).as_posix(): file_hash(path) for path in parameter_paths}
    if args.local_snapshot:
        goods_path = project / "data/sources/eldenring-local-params/extracted/EquipParamGoods.param.xml"
        parameter_inputs[goods_path.relative_to(project).as_posix()] = file_hash(goods_path)
    records, summary, issues = collect_acquisitions(
        existing=read_rows(original / "acquisitions.jsonl"), entities=entities,
        param_root=project / "data/sources/eldenring-local-params/regulation-bin",
        snapshot=args.snapshot.resolve(), project=project, regulation_ref=regulation_ref,
        reviewed_drops=read_rows(original / "creature_drop_relations.jsonl"),
    )
    importer = RecipeImporter()
    recipes = importer.load(entities=models)
    if recipes.rejected:
        raise ValueError("reviewed recipe import rejected records")
    recipe_rows = recipe_acquisitions(recipes.recipes, entity_ids={row.entity_id for row in models},
                                     source_refs=[ref.model_dump(mode="json") for ref in importer.source_refs])
    boss_rows, boss_issues = boss_reward_acquisitions(
        snapshot=args.boss_snapshot.resolve(), project=project,
        param_root=project / "data/sources/eldenring-local-params/regulation-bin",
        entity_ids={row.entity_id for row in models}, regulation_ref=regulation_ref,
    )
    issues.extend(boss_issues)
    frozen_ids = {row["entity_id"] for row in json.loads(
        (project / "artifacts/rag/p10/coverage/frozen-v3/catalog.json").read_text(encoding="utf-8"))}
    if {row.entity_id for row in recipes.supplemental_entities} - frozen_ids:
        raise ValueError("supplemental recipes require an explicit denominator extension")
    quest_root = args.quest_root.resolve()
    documents = read_rows(project / "data/normalized/documents.jsonl")
    quest = QuestDetailImporter(quest_root).load(entities=models, document_ids=(row["id"] for row in documents))
    quality = quest.quality_report or {}
    if quality.get("source_revisions", {}).get("full_mapping_config") != "sha256:" + normalized_text_sha256(project / "config/quest_full.json"):
        raise ValueError("quest source is not bound to the current reviewed mapping")
    quest_path = quest_root / "quest_reward_acquisitions.jsonl"
    if quality.get("outputs", {}).get(quest_path.name, {}).get("sha256") != file_hash(quest_path):
        raise ValueError("quest reward file is not bound by the quality report")
    quest_rows = read_rows(quest_path)
    stage_ids = {stage.stage_id for stage in quest.quest_stages}
    if any(row["earliest_stage"] not in stage_ids for row in quest_rows):
        raise ValueError("quest acquisition references an unknown stage")
    records = [row.model_dump(mode="json") for row in merge_quest_reward_acquisitions(
        (Acquisition.model_validate(row) for row in records),
        (Acquisition.model_validate(row) for row in [*recipe_rows, *quest_rows, *boss_rows]),
    )]
    records, event_summary, event_issues = collect_event_acquisitions(
        existing=records, entities=entities,
        param_root=project / "data/sources/eldenring-local-params/regulation-bin",
        snapshot=args.snapshot.resolve(), project=project, regulation_ref=regulation_ref,
    )
    issues.extend(event_issues)
    placement_summary = None
    if args.placement_snapshot or args.local_snapshot:
        if not args.candidate_review or not args.prior_targets:
            raise ValueError("placement expansion requires the frozen priority lists")
        path_targets = {row["entity_id"] for row in read_rows(args.candidate_review) if row["disposition"] == "candidate_only"}
        drop_ids = {row["entity_id"] for row in records if row["acquisition_type"] == "enemy_drop"}
        location_targets = {row["entity_id"] for row in read_rows(args.prior_targets)
                            if row["has_path"] and not row["has_location_text"] and row["entity_id"] in drop_ids}
        if len(path_targets) != 243 or len(location_targets) != 376:
            raise ValueError("priority scope differs from the agreed 243 paths / 376 drop locations")
    if args.placement_snapshot:
        records, placement_summary, placement_issues = collect_placed_acquisitions(
            existing=records, entities=entities,
            param_root=project / "data/sources/eldenring-local-params/regulation-bin",
            snapshot=args.snapshot.resolve(), placement_snapshot=args.placement_snapshot.resolve(),
            project=project, regulation_ref=regulation_ref,
            path_targets=path_targets, location_targets=path_targets | location_targets,
        )
        issues.extend(placement_issues)
    local_summary = None
    if args.local_snapshot:
        records, local_summary = collect_local_acquisitions(
            existing=records, entities=entities,
            param_root=project / "data/sources/eldenring-local-params/regulation-bin",
            snapshot=args.snapshot.resolve(), local_snapshot=args.local_snapshot.resolve(),
            project=project, regulation_ref=regulation_ref,
            path_targets=path_targets | location_targets, location_targets=path_targets | location_targets,
        )
    summary.update(records=len(records), added_records=len(records) - summary["original_records"],
                   mapped_entities=len({row["entity_id"] for row in records}),
                   additional_entities=sorted({row["entity_id"] for row in records} -
                                              {row["entity_id"] for row in read_rows(original / "acquisitions.jsonl")}),
                   recipe_acquisitions=len(recipe_rows), supplemental_recipe_paths=len(recipes.supplemental_entities),
                   boss_reward_acquisitions=len(boss_rows), boss_reward_issues=len(boss_issues), issues=len(issues),
                   quest_reward_acquisitions=len(quest_rows), quest_evidence_level="guide",
                   quest_source_counts=quest.counts, event_expansion=event_summary, placement_expansion=placement_summary,
                   local_expansion=local_summary)
    if any(file_hash(project / path) != digest for path, digest in parameter_inputs.items()):
        raise ValueError("local parameter input changed during mapping")
    p0_root = destination / "p0"
    p0_root.mkdir(parents=True)
    for source in original.iterdir():
        if source.is_file() and source.name not in {"acquisitions.jsonl", "manifest.json", "quality_report.json"}:
            shutil.copy2(source, p0_root / source.name)
    write_rows(p0_root / "acquisitions.jsonl", records)
    manifest = json.loads((original / "manifest.json").read_text(encoding="utf-8"))
    for output in manifest["outputs"]:
        if output["path"] == "acquisitions.jsonl":
            output.update(records=len(records), bytes=(p0_root / "acquisitions.jsonl").stat().st_size,
                          sha256=file_hash(p0_root / "acquisitions.jsonl"))
    manifest["p10_inputs"] = {
        "original": before, "snapshot_manifest_sha256": file_hash(args.snapshot / "manifest.json"),
        "parameter_inputs": parameter_inputs,
        "boss_snapshot_manifest_sha256": file_hash(args.boss_snapshot / "manifest.json"),
        "recipe_inputs": {path.name: file_hash(path) for path in importer.source_paths},
        "quest_inputs": {path.name: file_hash(path) for path in quest_root.iterdir() if path.is_file()},
        "transformers": {path.relative_to(project).as_posix(): file_hash(path) for path in (
            Path(__file__).resolve(), project / "src/elden_rag/ingest/player_acquisition.py")},
    }
    if args.placement_snapshot:
        manifest["p10_inputs"]["placement_snapshot_manifest_sha256"] = file_hash(args.placement_snapshot / "manifest.json")
    if args.local_snapshot:
        manifest["p10_inputs"]["local_snapshot_manifest_sha256"] = file_hash(args.local_snapshot / "manifest.json")
        path = project / "src/elden_rag/ingest/player_local_acquisition.py"
        manifest["p10_inputs"]["transformers"][path.relative_to(project).as_posix()] = file_hash(path)
    if args.placement_snapshot or args.local_snapshot:
        manifest["p10_inputs"]["priority_inputs"] = {
            path.resolve().relative_to(project).as_posix(): file_hash(path)
            for path in (args.candidate_review, args.prior_targets)}
    with (p0_root / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2, sort_keys=True)
    quality = json.loads((original / "quality_report.json").read_text(encoding="utf-8"))
    quality["counts"]["acquisitions.jsonl"] = len(records)
    quality["p10_acquisition_collection"] = summary
    with (p0_root / "quality_report.json").open("x", encoding="utf-8") as stream:
        json.dump(quality, stream, ensure_ascii=False, indent=2, sort_keys=True)
    write_rows(destination / "mapping-issues.jsonl", issues)
    summary["outputs"] = {name: file_hash(destination / name) for name in ("p0/acquisitions.jsonl", "mapping-issues.jsonl")}
    summary["original_files_unchanged"] = all(file_hash(original / name) == digest for name, digest in before.items())
    if not summary["original_files_unchanged"]:
        raise ValueError("original P0 files changed during package construction")
    with (destination / "collection-report.json").open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2, sort_keys=True)
    print(json.dumps({key: value for key, value in summary.items() if key != "additional_entities"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

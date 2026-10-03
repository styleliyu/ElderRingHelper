"""Audit the frozen P10 relation candidates against one immutable detail build.

The output is local evidence under artifacts, not a new relationship source.
Existing reviewed edges are listed, while per-character coverage stays pending
until a separate evidence review is supplied.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from elden_rag.storage.detail_repository import DetailReadOnlyRepository


ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "artifacts/rag/p10/coverage/frozen-v3"
DETAIL = ROOT / "artifacts/rag/p10/p3/wiki-v1/detail/p5-537db4bd7c10f002/build-manifest.json"
OUTPUT = ROOT / "artifacts/rag/p10/p3/character-directory-v1"
LOCAL_ZH_NAMES = ROOT / "data/sources/eldenring-local-game/zhocn/item_dlc02-msgbnd-dcx"
LOCAL_EN_NAMES = ROOT / "data/sources/eldenring-local-game-en/engus/item_dlc02-msgbnd-dcx"
OVERRIDES = ROOT / "config/p0_entity_overrides.json"


def canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def npc_names(root: Path) -> dict[str, tuple[str, str]]:
    """Map a game NPC ID to its original name and source FMG file."""
    result: dict[str, tuple[str, str]] = {}
    for suffix in ("", "_dlc01", "_dlc02"):
        path = root / f"NpcName{suffix}.fmg.xml"
        for entry in ET.parse(path).findall("./entries/text"):
            if entry.text and entry.text != "%null%":
                result[entry.attrib["id"]] = (entry.text, path.name)
    return result


def load_classification_reviews(path: Path) -> dict[str, dict[str, object]]:
    reviews: dict[str, dict[str, object]] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        row = json.loads(line)
        entity_id = row.get("entity_id")
        if not isinstance(entity_id, str) or entity_id in reviews:
            raise ValueError(f"invalid or duplicate review ID on line {line_number}")
        if row.get("classification") not in {
            "story_actor", "anonymous_or_type_actor", "world_object", "unresolved_placeholder"
        }:
            raise ValueError(f"invalid classification on line {line_number}")
        if not isinstance(row.get("reason"), str) or not row["reason"].strip():
            raise ValueError(f"missing classification reason on line {line_number}")
        if not isinstance(row.get("evidence_ids"), list) or not row["evidence_ids"]:
            raise ValueError(f"missing classification evidence on line {line_number}")
        reviews[entity_id] = row
    return reviews


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", type=Path, default=FROZEN)
    parser.add_argument("--detail-manifest", type=Path, default=DETAIL)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--zh-npc-names", type=Path, default=LOCAL_ZH_NAMES)
    parser.add_argument("--en-npc-names", type=Path, default=LOCAL_EN_NAMES)
    parser.add_argument("--overrides", type=Path, default=OVERRIDES)
    parser.add_argument("--classification-reviews", type=Path, default=None)
    args = parser.parse_args()
    output: Path = args.output.resolve()
    if output.exists():
        parser.error(f"output already exists: {output}")

    manifest = json.loads((args.frozen / "manifest.json").read_text(encoding="utf-8"))
    catalog_path = args.frozen / "relation-catalog.json"
    catalog_bytes = catalog_path.read_bytes()
    if hashlib.sha256(catalog_bytes).hexdigest() != manifest["outputs"]["relation-catalog.json"]:
        parser.error("frozen relation catalog hash mismatch")
    catalog = json.loads(catalog_bytes)
    ids = [row["entity_id"] for row in catalog]
    if len(ids) != manifest["relation_directory_candidates"] or len(set(ids)) != len(ids):
        parser.error("frozen candidate count or uniqueness mismatch")

    zh_names = npc_names(args.zh_npc_names)
    en_names = npc_names(args.en_npc_names)
    overrides = json.loads(args.overrides.read_text(encoding="utf-8"))
    manual_entries = overrides["entries"]
    identity_entries = {row["entity_id"]: row for row in overrides["identity_entities"]}
    classification_reviews = (
        load_classification_reviews(args.classification_reviews)
        if args.classification_reviews is not None else {}
    )
    if set(classification_reviews) - set(ids):
        parser.error("classification review has IDs outside frozen catalog")

    with DetailReadOnlyRepository.open_manifest(args.detail_manifest) as repository:
        entities = repository.get_entities_many(ids)
        if set(entities) != set(ids):
            parser.error(f"detail build is missing {len(set(ids) - set(entities))} frozen candidates")
        adjacency = repository.relations_for_entities(ids)
        edges = {
            row["relationship_id"]: row
            for rows in adjacency.values()
            for row in rows
        }
        if len(edges) != manifest["existing_relations"]:
            parser.error("reviewed relation count differs from frozen baseline")
        if any(
            row["source_entity_id"] not in entities or row["target_entity_id"] not in entities
            for row in edges.values()
        ):
            parser.error("reviewed relation endpoint is outside frozen candidates")

        review_rows = []
        for candidate in catalog:
            entity_id = candidate["entity_id"]
            entity = entities[entity_id]
            relation_ids = sorted(
                relation_id for relation_id, edge in edges.items()
                if entity_id in (edge["source_entity_id"], edge["target_entity_id"])
            )
            game_id = entity_id.removeprefix("er:npc:")
            if entity_id.startswith("er:npc:"):
                zh_name = zh_names.get(game_id)
                en_name = en_names.get(game_id)
                if zh_name is None or en_name is None:
                    parser.error(f"missing original NpcName for {entity_id}")
                if zh_name[0] != entity.get("name_zh") or en_name[0] != entity.get("name_en"):
                    parser.error(f"original NpcName differs from detail build for {entity_id}")
                name_evidence = [
                    f"local_game_zh_text:{zh_name[1]}:{game_id}",
                    f"local_game_en_text:{en_name[1]}:{game_id}",
                ]
            else:
                identity = identity_entries.get(entity_id)
                if identity is None or (identity["name_zh"], identity["name_en"]) != (
                    entity.get("name_zh"), entity.get("name_en")
                ):
                    parser.error(f"unmatched lore identity: {entity_id}")
                name_evidence = sorted(identity["evidence_document_ids"])
            manual_mapping = manual_entries.get(entity_id)
            if manual_mapping is not None and manual_mapping["entity_type"] != entity["entity_type"]:
                parser.error(f"P0 manual mapping type differs for {entity_id}")
            classification = classification_reviews.get(entity_id)
            if classification is not None:
                evidence_ids = classification["evidence_ids"]
                if not all(isinstance(value, str) and value in name_evidence for value in evidence_ids):
                    parser.error(f"classification evidence does not match original name: {entity_id}")
                if classification["classification"] != "story_actor" and (manual_mapping is not None or entity_id in identity_entries):
                    parser.error(f"non-story classification conflicts with P0 manual mapping: {entity_id}")
            review_rows.append({
                "entity_id": entity_id,
                "entity_type": entity["entity_type"],
                "is_dlc": bool(entity["is_dlc"]),
                "name_zh": entity.get("name_zh"),
                "name_en": entity.get("name_en"),
                "classification_review": "reviewed" if classification else "pending",
                "classification": classification["classification"] if classification else None,
                "classification_reason": classification["reason"] if classification else None,
                "classification_evidence_ids": classification["evidence_ids"] if classification else [],
                "relation_review": "pending",
                "reviewed_relation_ids": relation_ids,
                "name_evidence_ids": name_evidence,
                "prior_manual_classification": manual_mapping is not None or entity_id in identity_entries,
                "reason": "P0 category is a candidate classification; complete person and relation review is not recorded",
            })
        types = Counter(row["entity_type"] for row in review_rows)
        scopes = Counter("dlc" if row["is_dlc"] else "base" for row in review_rows)
        summary = {
            "schema_version": "p10-character-directory-audit-v2",
            "frozen_manifest_sha256": hashlib.sha256((args.frozen / "manifest.json").read_bytes()).hexdigest(),
            "relation_catalog_sha256": hashlib.sha256(catalog_bytes).hexdigest(),
            "detail_build_id": repository.build_id,
            "candidate_count": len(review_rows),
            "types": dict(sorted(types.items())),
            "scopes": dict(sorted(scopes.items())),
            "reviewed_edge_count": len(edges),
            "candidates_with_edges": sum(bool(row["reviewed_relation_ids"]) for row in review_rows),
            "npc_names_verified_count": sum(row["entity_id"].startswith("er:npc:") for row in review_rows),
            "prior_manual_classification_count": sum(row["prior_manual_classification"] for row in review_rows),
            "classification_reviewed_count": sum(row["classification_review"] == "reviewed" for row in review_rows),
            "relation_reviewed_count": 0,
            "status": "incomplete",
            "note": "Original names and supplied classification decisions are checked; exhaustive per-candidate relation review remains pending.",
        }
        if args.classification_reviews is not None:
            summary["classification_reviews_sha256"] = hashlib.sha256(
                args.classification_reviews.read_bytes()
            ).hexdigest()
    output.mkdir(parents=True)
    (output / "candidates.jsonl").write_text(
        "".join(canonical(row) + "\n" for row in review_rows), encoding="utf-8"
    )
    summary["candidates_sha256"] = hashlib.sha256((output / "candidates.jsonl").read_bytes()).hexdigest()
    (output / "summary.json").write_text(canonical(summary) + "\n", encoding="utf-8")
    print(canonical(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build an isolated detail database with audited P10 character classifications and relations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from elden_rag.storage.detail_builder import DetailSQLiteBuilder


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-root", type=Path,
        default=ROOT / "artifacts/rag/p10/p3/character-reviews-v3/detail",
    )
    parser.add_argument(
        "--audit-root", type=Path,
        default=ROOT / "artifacts/rag/p10/p3/character-directory-v6",
    )
    parser.add_argument(
        "--enemy-source-manifest", type=Path,
        default=ROOT / "artifacts/rag/p10/p3/enemies-v1/source-manifest.json",
    )
    parser.add_argument("--enrichment-path", type=Path)
    parser.add_argument("--original-dialogue-root", type=Path)
    parser.add_argument("--original-lore-root", type=Path)
    args = parser.parse_args()
    result = DetailSQLiteBuilder(
        p0_root=ROOT / "artifacts/rag/p10/p3/priority-expansion-v1/package-v6/p0",
        quest_root=ROOT / "artifacts/rag/p10/p3/wiki-v1/quest",
        enemy_source_manifest_path=args.enemy_source_manifest,
        output_root=args.output_root,
        include_crafting=True,
        character_audit_root=args.audit_root,
        character_classification_path=ROOT / "config/p10_character_classification_reviews.jsonl",
        character_relation_path=ROOT / "config/p10_character_relationship_reviews.json",
        enrichment_path=args.enrichment_path,
        original_dialogue_root=args.original_dialogue_root,
        original_lore_root=args.original_lore_root,
    ).build()
    print(json.dumps({
        "build_id": result.build_id,
        "manifest_path": str(result.build_manifest_path),
        "classification_count": result.manifest.counts["character_directory_reviews"],
        "new_relation_count": result.manifest.counts["character_relation_reviews"],
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

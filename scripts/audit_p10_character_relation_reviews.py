"""Validate staged P10 relationship decisions against immutable local game text.

Only source locators and hashes are tracked. The game text stays in local input.
This audit does not publish a new fact database or mark candidate coverage complete.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
REVIEWS = ROOT / "config/p10_character_relationship_reviews.json"
FROZEN = ROOT / "artifacts/rag/p10/coverage/frozen-v3/relation-catalog.json"
LOCAL_TEXT = ROOT / "data/sources/eldenring-local-game-en/engus/item_dlc02-msgbnd-dcx"
BASE_RELATIONS = ROOT / "data/p0/character_relationships.jsonl"
OUTPUT = ROOT / "artifacts/rag/p10/p3/character-relation-reviews-v1"
RELATION_TYPES = {
    "child_of": ("kinship", "directed"),
    "sibling_of": ("kinship", "symmetric"),
    "serves": ("allegiance", "directed"),
    "mentor_of": ("mentorship", "directed"),
    "hostile_to": ("hostility", "directed"),
    "consort_of": ("consort", "directed"),
    "friend_of": ("friendship", "symmetric"),
    "companion_of": ("companionship", "symmetric"),
    "quest_associated_with": ("quest", "symmetric"),
    "key_event_co_participant": ("key_event", "symmetric"),
    "family_of": ("kinship", "symmetric"),
    "associated_with": ("association", "symmetric"),
    "allied_with": ("alliance", "symmetric"),
}


def canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def source_text(path: Path, record_id: str) -> str:
    matches = [
        entry.text
        for entry in ET.parse(path).findall("./entries/text")
        if entry.attrib.get("id") == record_id
    ]
    if len(matches) != 1 or not matches[0] or matches[0] == "%null%":
        raise ValueError(f"missing or duplicate source record: {path.name}:{record_id}")
    return matches[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", type=Path, default=REVIEWS)
    parser.add_argument("--frozen", type=Path, default=FROZEN)
    parser.add_argument("--base-relations", type=Path, default=BASE_RELATIONS)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f"output already exists: {output}")

    ids = {row["entity_id"] for row in json.loads(args.frozen.read_text(encoding="utf-8"))}
    if len(ids) != 484:
        parser.error("frozen catalog does not contain 484 unique IDs")
    existing = {
        json.loads(line)["relationship_id"]
        for line in args.base_relations.read_text(encoding="utf-8").splitlines()
        if line
    }
    if len(existing) != 22:
        parser.error("baseline relationship count differs from 22")
    reviews = json.loads(args.reviews.read_text(encoding="utf-8"))
    if reviews.get("schema_version") != 1 or not isinstance(reviews.get("records"), list):
        parser.error("unsupported review manifest")

    seen = set(existing)
    validated = []
    for row in reviews["records"]:
        relation_id = row["relationship_id"]
        if relation_id in seen:
            parser.error(f"duplicate relationship ID: {relation_id}")
        seen.add(relation_id)
        source_id = row["source_entity_id"]
        target_id = row["target_entity_id"]
        if source_id not in ids or target_id not in ids or source_id == target_id:
            parser.error(f"relationship endpoints are invalid: {relation_id}")
        relation_type = row["relationship_type"]
        if RELATION_TYPES.get(relation_type) != (
            row["relationship_category"], row["directionality"]
        ):
            parser.error(f"relationship type contract differs: {relation_id}")
        assertion_type = row["assertion_type"]
        certainty = row["certainty"]
        if (assertion_type, certainty) not in {
            ("direct_fact", "confirmed"), ("plot_inference", "high")
        }:
            parser.error(f"fact/inference contract differs: {relation_id}")
        if not isinstance(row.get("review_note"), str) or not row["review_note"].strip():
            parser.error(f"review note missing: {relation_id}")

        path = (ROOT / row["source_file"]).resolve()
        if not path.is_relative_to(LOCAL_TEXT.resolve()) or not path.name.endswith(".fmg.xml"):
            parser.error(f"source outside pinned local game text: {relation_id}")
        value = source_text(path, row["source_record_id"])
        if hashlib.sha256(value.encode("utf-8")).hexdigest() != row["source_text_sha256"]:
            parser.error(f"source text changed: {relation_id}")
        validated.append(row)

    summary = {
        "schema_version": "p10-character-relation-review-audit-v1",
        "review_manifest_sha256": hashlib.sha256(args.reviews.read_bytes()).hexdigest(),
        "frozen_catalog_sha256": hashlib.sha256(args.frozen.read_bytes()).hexdigest(),
        "baseline_relation_count": len(existing),
        "new_reviewed_relation_count": len(validated),
        "involved_candidate_count": len({
            value for row in validated
            for value in (row["source_entity_id"], row["target_entity_id"])
        }),
        "per_candidate_relation_coverage_complete": False,
        "candidate_review_decision_count": len(reviews.get("directory_review", {}).get("candidates", [])),
        "source_review_decision_count": len(reviews.get("directory_review", {}).get("source_reviews", [])),
        "status": "staged_not_built",
    }
    output.mkdir(parents=True)
    (output / "summary.json").write_text(canonical(summary) + "\n", encoding="utf-8")
    print(canonical(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

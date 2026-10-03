"""Validate optional, local-only P10 character review inputs for a detail build."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping
import xml.etree.ElementTree as ET

_ROOT = Path(__file__).resolve().parents[3]
_LOCAL_TEXT = (_ROOT / "data/sources/eldenring-local-game-en/engus/item_dlc02-msgbnd-dcx").resolve()
_TYPES = {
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
_REVIEW_RESULTS = frozenset({
    "evidenced_subset", "unknown", "identity_variant", "ambiguous_identity",
    "not_individual", "not_character", "placeholder",
})


class CharacterReviewInputError(ValueError):
    """Raised when optional review inputs fail their offline validation."""


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CharacterReviewInputError(f"invalid character review input {path}: {exc}") from exc


@dataclass(frozen=True, slots=True)
class CharacterReviews:
    classifications: tuple[dict[str, Any], ...]
    relations: tuple[dict[str, Any], ...]
    input_manifest: dict[str, Any]
    directory_decisions: tuple[dict[str, Any], ...] = ()


def load_character_reviews(
    *,
    audit_root: Path,
    classification_path: Path,
    relation_path: Path,
    entities: Iterable[Any],
    existing_relation_ids: Iterable[str],
    existing_relation_endpoints: Mapping[str, tuple[str, str]] | None = None,
) -> CharacterReviews:
    """Require a pinned 484-row name/classification audit and source-checked edges."""

    summary_path = audit_root / "summary.json"
    candidates_path = audit_root / "candidates.jsonl"
    summary = _json(summary_path)
    if (
        summary.get("schema_version") != "p10-character-directory-audit-v2"
        or summary.get("candidate_count") != 484
        or summary.get("classification_reviewed_count") != 484
        or summary.get("relation_reviewed_count") != 0
        or summary.get("candidates_sha256") != _sha(candidates_path)
        or summary.get("classification_reviews_sha256") != _sha(classification_path)
    ):
        raise CharacterReviewInputError("character classification audit or input hash differs")
    try:
        candidates = [json.loads(line) for line in candidates_path.read_text(encoding="utf-8").splitlines() if line]
        decisions = [json.loads(line) for line in classification_path.read_text(encoding="utf-8").splitlines() if line]
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CharacterReviewInputError(f"invalid character classification rows: {exc}") from exc
    if len(candidates) != 484 or len(decisions) != 484:
        raise CharacterReviewInputError("character classification rows must cover the frozen 484 IDs")
    entity_rows = {entity.entity_id: entity for entity in entities}
    candidate_ids: set[str] = set()
    classifications: list[dict[str, Any]] = []
    decisions_by_id = {row.get("entity_id"): row for row in decisions}
    if len(decisions_by_id) != 484:
        raise CharacterReviewInputError("duplicate character classification decision")
    for row in candidates:
        entity_id = row.get("entity_id")
        if not isinstance(entity_id, str) or entity_id in candidate_ids:
            raise CharacterReviewInputError("duplicate or missing character candidate ID")
        candidate_ids.add(entity_id)
        entity = entity_rows.get(entity_id)
        decision = decisions_by_id.get(entity_id)
        if entity is None or decision is None:
            raise CharacterReviewInputError(f"character candidate missing from build: {entity_id}")
        if (
            row.get("name_zh") != entity.name_zh
            or row.get("name_en") != entity.name_en
            or row.get("entity_type") != entity.entity_type
            or bool(row.get("is_dlc")) != bool(entity.is_dlc)
            or row.get("classification_review") != "reviewed"
            or row.get("relation_review") != "pending"
            or row.get("classification") != decision.get("classification")
            or row.get("classification_reason") != decision.get("reason")
            or row.get("classification_evidence_ids") != decision.get("evidence_ids")
            or decision.get("classification") not in {
                "story_actor", "anonymous_or_type_actor", "world_object", "unresolved_placeholder"
            }
            or not isinstance(decision.get("reason"), str)
            or not decision["reason"].strip()
            or not isinstance(decision.get("evidence_ids"), list)
            or not decision["evidence_ids"]
            or any(value not in row.get("name_evidence_ids", ()) for value in decision["evidence_ids"])
        ):
            raise CharacterReviewInputError(f"character classification does not match audited build: {entity_id}")
        classifications.append(decision)
    actual_ids = {
        entity.entity_id for entity in entity_rows.values()
        if entity.entity_type in {"character", "boss", "creature"} and (entity.name_zh or entity.name_en)
    }
    if candidate_ids != actual_ids:
        raise CharacterReviewInputError("character audit differs from this build's candidate universe")

    review_manifest = _json(relation_path)
    if review_manifest.get("schema_version") != 1 or not isinstance(review_manifest.get("records"), list):
        raise CharacterReviewInputError("unsupported character relation review manifest")
    seen = set(existing_relation_ids)
    baseline_ids = set(seen)
    relations: list[dict[str, Any]] = []
    source_hashes: dict[str, str] = {}
    parsed_sources: dict[Path, dict[str, str | None]] = {}
    mapping_hashes: dict[str, str] = {}

    def checked_source(row: Mapping[str, Any]) -> str:
        source_file = row.get("source_file")
        if not isinstance(source_file, str):
            raise CharacterReviewInputError("missing character relationship source")
        path = (_ROOT / source_file).resolve()
        if not path.is_relative_to(_LOCAL_TEXT) or not path.name.endswith(".fmg.xml"):
            raise CharacterReviewInputError("character relationship source outside local game text")
        if path not in parsed_sources:
            try:
                entries = ET.parse(path).findall("./entries/text")
                values = {entry.attrib.get("id"): entry.text for entry in entries}
                if len(values) != len(entries):
                    raise CharacterReviewInputError("duplicate local game source record")
            except (OSError, ET.ParseError) as exc:
                raise CharacterReviewInputError(f"unreadable character relationship source: {exc}") from exc
            parsed_sources[path] = values
            source_hashes[source_file] = _sha(path)
        value = parsed_sources[path].get(row.get("source_record_id"))
        if not value or value == "%null%" or hashlib.sha256(value.encode("utf-8")).hexdigest() != row.get("source_text_sha256"):
            raise CharacterReviewInputError("character relationship source text differs")
        return value

    for row in review_manifest["records"]:
        relation_id = row.get("relationship_id")
        if not isinstance(relation_id, str) or not relation_id.startswith("rel:p10:") or relation_id in seen:
            raise CharacterReviewInputError(f"invalid or duplicate character relationship ID: {relation_id}")
        seen.add(relation_id)
        source_id, target_id = row.get("source_entity_id"), row.get("target_entity_id")
        if source_id not in candidate_ids or target_id not in candidate_ids or source_id == target_id:
            raise CharacterReviewInputError(f"character relationship endpoints differ: {relation_id}")
        if _TYPES.get(row.get("relationship_type")) != (
            row.get("relationship_category"), row.get("directionality")
        ):
            raise CharacterReviewInputError(f"character relationship type differs: {relation_id}")
        if (row.get("assertion_type"), row.get("certainty")) not in {
            ("direct_fact", "confirmed"), ("plot_inference", "high")
        } or not isinstance(row.get("review_note"), str) or not row["review_note"].strip():
            raise CharacterReviewInputError(f"character relationship review boundary differs: {relation_id}")
        if row["relationship_type"] == "key_event_co_participant" and not row.get("event_name"):
            raise CharacterReviewInputError(f"character event name missing: {relation_id}")
        mapping = row.get("endpoint_mapping")
        if mapping is not None:
            mapping_file = "config/quest_full.json"
            mapping_path = _ROOT / mapping_file
            data = _json(mapping_path)
            mapped_ids = {entity_id for quest in data["questlines"] for entity_id in quest["character_entity_ids"]}
            selected_ids = mapping.get("entity_ids")
            if (mapping.get("file") != mapping_file or mapping.get("sha256") != _sha(mapping_path)
                or not isinstance(selected_ids, list) or not selected_ids
                or set(selected_ids) - ({source_id, target_id} & mapped_ids)):
                raise CharacterReviewInputError(f"character endpoint mapping differs: {relation_id}")
            mapping_hashes[mapping_file] = _sha(mapping_path)
        relations.append({**row, "source_text": checked_source(row)})

    directory_review = review_manifest.get("directory_review")
    directory_decisions: list[dict[str, Any]] = []
    source_review_count = 0
    if directory_review is not None:
        if (directory_review.get("schema_version") != 1
            or directory_review.get("scope") != "catalog_identity_and_selected_relationship_evidence"
            or directory_review.get("relationship_coverage") != "partial"
            or not directory_review.get("scope_note")):
            raise CharacterReviewInputError("character directory review scope differs")
        source_reviews = directory_review.get("source_reviews")
        if not isinstance(source_reviews, list) or not source_reviews:
            raise CharacterReviewInputError("character directory source decisions missing")
        source_keys: set[tuple[str, str]] = set()
        for row in source_reviews:
            checked_source(row)
            key = (row["source_file"], row["source_record_id"])
            if key in source_keys or not row.get("note") or not row.get("result"):
                raise CharacterReviewInputError("duplicate or incomplete source decision")
            source_keys.add(key)
            if not isinstance(row.get("candidate_ids"), list) or set(row["candidate_ids"]) - candidate_ids:
                raise CharacterReviewInputError("source decision candidate differs")
        source_review_count = len(source_reviews)
        rows = directory_review.get("candidates")
        if not isinstance(rows, list) or len(rows) != 484:
            raise CharacterReviewInputError("candidate relationship decisions must cover 484 IDs")
        reviewed_ids: set[str] = set()
        endpoints = dict(existing_relation_endpoints or {})
        endpoints.update({row["relationship_id"]: (row["source_entity_id"], row["target_entity_id"]) for row in relations})
        classification_by_id = {row["entity_id"]: row for row in classifications}
        for row in rows:
            eid = row.get("entity_id")
            if eid not in candidate_ids or eid in reviewed_ids:
                raise CharacterReviewInputError("duplicate or missing candidate relationship decision")
            reviewed_ids.add(eid)
            ids = row.get("reviewed_relation_ids")
            if (row.get("review_status") != "reviewed" or row.get("result") not in _REVIEW_RESULTS
                or not isinstance(row.get("note"), str) or not row["note"].strip()
                or row.get("evidence_ids") != classification_by_id[eid]["evidence_ids"]
                or not isinstance(ids, list) or len(set(ids)) != len(ids)
                or set(ids) - seen
                or any(eid not in endpoints[rid] for rid in ids if rid in endpoints)
                or bool(ids) != (row["result"] == "evidenced_subset")):
                raise CharacterReviewInputError(f"candidate relationship decision differs: {eid}")
            expected_ids = {rid for rid, pair in endpoints.items() if eid in pair}
            if expected_ids != (set(ids) - (baseline_ids - set(endpoints))):
                raise CharacterReviewInputError(f"candidate relationship incidence differs: {eid}")
            directory_decisions.append(row)
    return CharacterReviews(
        classifications=tuple(sorted(classifications, key=lambda row: row["entity_id"])),
        relations=tuple(sorted(relations, key=lambda row: row["relationship_id"])),
        input_manifest={
            "schema_version": "p10-character-review-input-v1",
            "audit_summary_sha256": _sha(summary_path),
            "audit_candidates_sha256": _sha(candidates_path),
            "classification_reviews_sha256": _sha(classification_path),
            "relation_reviews_sha256": _sha(relation_path),
            "local_source_sha256": dict(sorted(source_hashes.items())),
            "endpoint_mapping_sha256": mapping_hashes,
            "candidate_count": 484,
            "reviewed_relation_count": len(relations),
            "candidate_relationship_decision_count": len(directory_decisions),
            "source_review_count": source_review_count,
            "relationship_coverage": "partial",
        },
        directory_decisions=tuple(directory_decisions),
    )

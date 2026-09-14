from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = PROJECT_ROOT / "evals" / "p1"
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "rag" / "golden-set.schema.json"
EXPECTED_STRATA = {
    "exact_name_alias",
    "item_detail_acquisition",
    "theme_type_stat",
    "location_association",
    "character_relationship_lore",
    "multi_keyword_intersection",
    "empty_ambiguity",
    "base_dlc_identity_pve_boundary",
}


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalized_query(query: str) -> str:
    return re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", query.casefold())


def test_every_record_conforms_to_json_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    for split in ("dev", "acceptance"):
        for record in _load_jsonl(EVAL_ROOT / f"{split}.jsonl"):
            errors = sorted(validator.iter_errors(record), key=lambda item: list(item.path))
            assert not errors, f"{record.get('query_id')}: {errors}"


def test_stratified_counts_and_query_ids_are_stable() -> None:
    dev = _load_jsonl(EVAL_ROOT / "dev.jsonl")
    acceptance = _load_jsonl(EVAL_ROOT / "acceptance.jsonl")
    all_records = dev + acceptance

    assert len(dev) == 96
    assert len(acceptance) == 64
    assert len({record["query_id"] for record in all_records}) == 160
    assert {record["primary_stratum"] for record in all_records} == EXPECTED_STRATA
    assert Counter(record["primary_stratum"] for record in dev) == {
        stratum: 12 for stratum in EXPECTED_STRATA
    }
    assert Counter(record["primary_stratum"] for record in acceptance) == {
        stratum: 8 for stratum in EXPECTED_STRATA
    }
    assert all(record["split"] == "dev" for record in dev)
    assert all(record["split"] == "acceptance" for record in acceptance)


def test_splits_have_no_query_or_equivalent_rewrite_leakage() -> None:
    dev = _load_jsonl(EVAL_ROOT / "dev.jsonl")
    acceptance = _load_jsonl(EVAL_ROOT / "acceptance.jsonl")

    assert {
        record["equivalence_group"] for record in dev
    }.isdisjoint(record["equivalence_group"] for record in acceptance)
    assert {
        _normalized_query(record["query"]) for record in dev
    }.isdisjoint(_normalized_query(record["query"]) for record in acceptance)


def test_entity_and_relationship_judgments_reference_p0() -> None:
    entities = {
        record["entity_id"]: record
        for record in (
            json.loads(line)
            for line in (PROJECT_ROOT / "data" / "p0" / "entities.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        )
    }
    entity_ids = set(entities)
    relationship_ids = {
        json.loads(line)["relationship_id"]
        for line in (PROJECT_ROOT / "data" / "p0" / "entities.jsonl")
        .with_name("character_relationships.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    }

    for split in ("dev", "acceptance"):
        for record in _load_jsonl(EVAL_ROOT / f"{split}.jsonl"):
            required = set(record["required_entity_ids"])
            acceptable = set(record["acceptable_entity_ids"])
            forbidden = set(record["forbidden_entity_ids"])
            assert not required & acceptable
            assert not required & forbidden
            assert not acceptable & forbidden
            assert required | acceptable | forbidden <= entity_ids
            expected_relationships = set(
                record["evidence_requirements"]["required_relationship_ids"]
            )
            assert expected_relationships <= relationship_ids
            if expected_relationships:
                assert record["evidence_requirements"]["relationship_mode"] != "none"
            scope = record["data_scope"]["content_scope"]
            if scope in {"base", "dlc"}:
                expected_dlc = scope == "dlc"
                assert all(entities[entity_id]["is_dlc"] is expected_dlc for entity_id in required)


def test_structured_evidence_judgments_have_p0_backing_records() -> None:
    records = [
        record
        for split in ("dev", "acceptance")
        for record in _load_jsonl(EVAL_ROOT / f"{split}.jsonl")
    ]
    p0_root = PROJECT_ROOT / "data" / "p0"
    acquisition_ids = {
        json.loads(line)["entity_id"]
        for line in (p0_root / "acquisitions.jsonl").read_text(encoding="utf-8").splitlines()
    }
    theme_ids = {
        row["entity_id"]
        for row in (
            json.loads(line)
            for line in (p0_root / "theme_tags.jsonl").read_text(encoding="utf-8").splitlines()
        )
        if row["include_in_build"]
    }
    stats_by_context = {
        (row["entity_id"], row["context"])
        for row in (
            json.loads(line)
            for line in (p0_root / "pve_stats.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }

    for record in records:
        evidence_types = set(record["evidence_requirements"]["evidence_types"])
        required = set(record["required_entity_ids"])
        if "acquisition" in evidence_types:
            assert required <= acquisition_ids
        if "theme_tag" in evidence_types:
            assert required <= theme_ids
        if "stat" in evidence_types:
            context = record["data_scope"]["stat_context"]
            allowed = {"shared", "pve"} if context in {"default_pve", "pve"} else {context}
            assert all(
                any((entity_id, allowed_context) in stats_by_context for allowed_context in allowed)
                for entity_id in required
            )


def test_empty_queries_are_status_only_and_evidence_free() -> None:
    records = _load_jsonl(EVAL_ROOT / "dev.jsonl") + _load_jsonl(
        EVAL_ROOT / "acceptance.jsonl"
    )
    empty = [record for record in records if record["expected_status"] == "empty"]

    assert sum(
        record["primary_stratum"] == "empty_ambiguity" for record in empty
    ) == 10
    for record in empty:
        assert not record["required_entity_ids"]
        assert not record["acceptable_entity_ids"]
        assert record["evidence_requirements"]["minimum_evidence_count"] == 0
        assert record["evidence_requirements"]["source_required"] is False


def test_acceptance_hash_is_frozen_by_manifest() -> None:
    manifest = json.loads((EVAL_ROOT / "manifest.json").read_text(encoding="utf-8"))

    for split in ("dev", "acceptance"):
        entry = manifest["files"][split]
        path = PROJECT_ROOT / entry["path"]
        assert len(_load_jsonl(path)) == entry["records"]
        assert _sha256(path) == entry["sha256"]
    assert manifest["files"]["acceptance"]["frozen"] is True
    assert manifest["baseline_semantics"].startswith("legacy_behavior_reference_only")


def test_legacy_baseline_is_complete_but_not_gate_eligible() -> None:
    manifest = json.loads((EVAL_ROOT / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["baseline_report"]
    path = PROJECT_ROOT / entry["path"]
    report = json.loads(path.read_text(encoding="utf-8"))

    assert _sha256(path) == entry["sha256"]
    assert report["report_kind"] == "legacy_behavior_reference"
    assert report["gate_eligible"] is False
    assert report["queries"] == entry["records"] == 160
    assert len(report["per_query"]) == 160
    assert {row["query_id"] for row in report["per_query"]} == {
        record["query_id"]
        for split in ("dev", "acceptance")
        for record in _load_jsonl(EVAL_ROOT / f"{split}.jsonl")
    }

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[3]
P2_ROOT = PROJECT_ROOT / "evals" / "p2"
P0_ROOT = PROJECT_ROOT / "data" / "p0"
P2_SCHEMA_PATH = PROJECT_ROOT / "schemas" / "rag" / "p2-golden-set.schema.json"
PLAN_SCHEMA_PATH = PROJECT_ROOT / "schemas" / "rag" / "p2-experiment-plan.schema.json"
PLAN_PATH = P2_ROOT / "experiment-plan.yaml"
MANIFEST_PATH = P2_ROOT / "manifest.json"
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


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalized_query(query: str) -> str:
    return re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", query.casefold())


def test_p2_schema_and_preregistered_plan_are_valid() -> None:
    p2_schema = _load_json(P2_SCHEMA_PATH)
    plan_schema = _load_json(PLAN_SCHEMA_PATH)
    Draft202012Validator.check_schema(p2_schema)
    Draft202012Validator.check_schema(plan_schema)

    plan = _load_json(PLAN_PATH)
    errors = sorted(Draft202012Validator(plan_schema).iter_errors(plan), key=lambda item: list(item.path))
    assert not errors, errors

    candidates = plan["model_candidates"]
    assert len(candidates) == 3
    assert [candidate["candidate_id"] for candidate in candidates] == [
        "bge-small-zh-v1-5",
        "bge-base-zh-v1-5",
        "bge-large-zh-v1-5",
    ]
    for candidate in candidates:
        assert candidate["license"] == "MIT"
        assert re.fullmatch(r"[0-9a-f]{40}", candidate["revision"])
        assert candidate["model_card_url"].startswith("https://huggingface.co/BAAI/")
        assert candidate["size_source_url"].startswith("https://huggingface.co/BAAI/")
        assert candidate["selection_status"] == "shortlisted"
        assert candidate["exclusion_reason"]
    assert plan["embedding_protocol"]["weights_not_in_repository"] is True
    assert plan["retrieval_protocol"]["fusion"] == "rrf"
    assert plan["retrieval_protocol"]["output_k"] == 20


def test_p2_records_are_stratified_and_split_without_leakage() -> None:
    dev = _load_jsonl(P2_ROOT / "dev.jsonl")
    acceptance = _load_jsonl(P2_ROOT / "acceptance.jsonl")
    all_records = dev + acceptance

    assert len(dev) == 32
    assert len(acceptance) == 16
    assert len({record["query_id"] for record in all_records}) == 48
    assert {record["primary_stratum"] for record in all_records} == EXPECTED_STRATA
    assert Counter(record["primary_stratum"] for record in dev) == {
        stratum: 4 for stratum in EXPECTED_STRATA
    }
    assert Counter(record["primary_stratum"] for record in acceptance) == {
        stratum: 2 for stratum in EXPECTED_STRATA
    }
    assert Counter(record["challenge_type"] for record in all_records) == {
        "semantic_entity_description": 6,
        "implicit_attribute": 12,
        "semantic_location_context": 6,
        "relationship_paraphrase": 6,
        "multi_concept": 6,
        "negative_semantic": 6,
        "scope_boundary": 6,
    }
    assert all(record["split"] == "dev" for record in dev)
    assert all(record["split"] == "acceptance" for record in acceptance)

    assert {
        record["equivalence_group"] for record in dev
    }.isdisjoint(record["equivalence_group"] for record in acceptance)
    assert {
        _normalized_query(record["query"]) for record in dev
    }.isdisjoint(_normalized_query(record["query"]) for record in acceptance)
    p1_acceptance = _load_jsonl(PROJECT_ROOT / "evals" / "p1" / "acceptance.jsonl")
    assert {
        _normalized_query(record["query"]) for record in all_records
    }.isdisjoint(_normalized_query(record["query"]) for record in p1_acceptance)


def test_p2_judgments_and_structured_evidence_reference_p0() -> None:
    records = _load_jsonl(P2_ROOT / "dev.jsonl") + _load_jsonl(P2_ROOT / "acceptance.jsonl")
    entities = {row["entity_id"]: row for row in _load_jsonl(P0_ROOT / "entities.jsonl")}
    entity_ids = set(entities)
    relationship_ids = {
        row["relationship_id"] for row in _load_jsonl(P0_ROOT / "character_relationships.jsonl")
    }
    acquisition_ids = {row["entity_id"] for row in _load_jsonl(P0_ROOT / "acquisitions.jsonl")}
    theme_ids = {
        row["entity_id"]
        for row in _load_jsonl(P0_ROOT / "theme_tags.jsonl")
        if row["include_in_build"]
    }
    stats_by_context = {
        (row["entity_id"], row["context"])
        for row in _load_jsonl(P0_ROOT / "pve_stats.jsonl")
    }

    for record in records:
        required = set(record["required_entity_ids"])
        acceptable = set(record["acceptable_entity_ids"])
        forbidden = set(record["forbidden_entity_ids"])
        assert not required & acceptable
        assert not required & forbidden
        assert not acceptable & forbidden
        assert required | acceptable | forbidden <= entity_ids

        evidence = record["evidence_requirements"]
        expected_relationships = set(evidence["required_relationship_ids"])
        assert expected_relationships <= relationship_ids
        if expected_relationships:
            assert evidence["relationship_mode"] != "none"

        scope = record["data_scope"]["content_scope"]
        if scope in {"base", "dlc"}:
            expected_dlc = scope == "dlc"
            assert all(entities[entity_id]["is_dlc"] is expected_dlc for entity_id in required)

        evidence_types = set(evidence["evidence_types"])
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


def test_p2_negative_queries_are_status_only() -> None:
    records = _load_jsonl(P2_ROOT / "dev.jsonl") + _load_jsonl(P2_ROOT / "acceptance.jsonl")
    negative = [record for record in records if record["challenge_type"] == "negative_semantic"]

    assert len(negative) == 6
    for record in negative:
        assert record["expected_status"] == "empty"
        assert not record["required_entity_ids"]
        assert not record["acceptable_entity_ids"]
        assert record["evidence_requirements"]["minimum_evidence_count"] == 0
        assert record["evidence_requirements"]["source_required"] is False


def test_p2_manifest_freezes_inputs_and_binds_p1_baseline() -> None:
    manifest = _load_json(MANIFEST_PATH)
    assert manifest["status"] == "pre_registered_frozen_acceptance"
    assert manifest["split_policy"]["p1_acceptance_unchanged"] is True

    for path_key, hash_key in (("schema_path", "schema_sha256"), ("plan_path", "plan_sha256")):
        path = PROJECT_ROOT / manifest[path_key]
        assert _sha256(path) == manifest[hash_key]

    for split in ("dev", "acceptance"):
        entry = manifest["files"][split]
        path = PROJECT_ROOT / entry["path"]
        assert len(_load_jsonl(path)) == entry["records"]
        assert _sha256(path) == entry["sha256"]
    assert manifest["files"]["acceptance"]["frozen"] is True

    p1_acceptance = PROJECT_ROOT / "evals" / "p1" / "acceptance.jsonl"
    assert _sha256(p1_acceptance) == manifest["split_policy"]["p1_acceptance_sha256"]
    assert manifest["source_snapshot"]["p1_build_id"] == "p1-4529453fc01e697b"
    assert manifest["distribution"]["primary_stratum"] == {
        stratum: 6 for stratum in EXPECTED_STRATA
    }

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

import jsonschema

from elden_rag.retrieval.evidence_hydrator import evidence_contract_type
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
BUILD_ROOT = ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"
P21_ROOT = ROOT / "evals" / "p2_1"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _jsonl(path: Path) -> tuple[dict, ...]:
    return tuple(
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def _normalise_query(value: str) -> str:
    return re.sub(r"[^0-9a-z\u3400-\u9fff]+", "", value.casefold())


def test_p21_schema_split_distribution_and_manifest_are_frozen() -> None:
    schema = json.loads((ROOT / "schemas/rag/p2_1-golden-set.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    dev = _jsonl(P21_ROOT / "dev.jsonl")
    acceptance = _jsonl(P21_ROOT / "acceptance.jsonl")
    records = (*dev, *acceptance)
    for record in records:
        errors = sorted(validator.iter_errors(record), key=lambda error: list(error.path))
        assert errors == [], errors[0].message if errors else ""
    assert len(dev) == 32
    assert len(acceptance) == 16
    assert len({record["query_id"] for record in records}) == 48
    assert {
        key: sum(record["primary_stratum"] == key for record in records)
        for key in sorted({record["primary_stratum"] for record in records})
    } == {
        "base_dlc_identity_pve_boundary": 6,
        "character_relationship_lore": 6,
        "empty_ambiguity": 6,
        "exact_name_alias": 6,
        "item_detail_acquisition": 6,
        "location_association": 6,
        "multi_keyword_intersection": 6,
        "theme_type_stat": 6,
    }
    assert {
        key: sum(record["challenge_type"] == key for record in records)
        for key in sorted({record["challenge_type"] for record in records})
    } == {
        "implicit_attribute": 12,
        "multi_concept": 6,
        "negative_semantic": 6,
        "relationship_paraphrase": 6,
        "scope_boundary": 6,
        "semantic_entity_description": 6,
        "semantic_location_context": 6,
    }
    assert {record["query_id"] for record in dev}.isdisjoint(
        {record["query_id"] for record in acceptance}
    )
    assert {record["equivalence_group"] for record in dev}.isdisjoint(
        {record["equivalence_group"] for record in acceptance}
    )

    manifest = json.loads((P21_ROOT / "manifest.json").read_text(encoding="utf-8"))
    plan_path = ROOT / manifest["plan_path"]
    assert _sha256(ROOT / manifest["schema_path"]) == manifest["schema_sha256"]
    assert _sha256(plan_path) == manifest["plan_sha256"]
    assert _sha256(ROOT / manifest["files"]["dev"]["path"]) == manifest["files"]["dev"]["sha256"]
    assert _sha256(ROOT / manifest["files"]["acceptance"]["path"]) == manifest["files"]["acceptance"]["sha256"]
    assert manifest["files"]["acceptance"]["frozen"] is True
    assert manifest["split_policy"]["p1_acceptance_unchanged"] is True


def test_p21_has_no_cross_split_or_registered_p1_p2_dev_query_leakage() -> None:
    dev = _jsonl(P21_ROOT / "dev.jsonl")
    acceptance = _jsonl(P21_ROOT / "acceptance.jsonl")
    dev_queries = {_normalise_query(record["query"]) for record in dev}
    acceptance_queries = {_normalise_query(record["query"]) for record in acceptance}
    assert "" not in dev_queries | acceptance_queries
    assert dev_queries.isdisjoint(acceptance_queries)
    registered_queries = {
        _normalise_query(record["query"])
        for relative in ("evals/p1/dev.jsonl", "evals/p1/acceptance.jsonl", "evals/p2/dev.jsonl")
        for record in _jsonl(ROOT / relative)
    }
    assert (dev_queries | acceptance_queries).isdisjoint(registered_queries)


def test_p21_references_only_existing_entities_and_typed_support() -> None:
    records = (*_jsonl(P21_ROOT / "dev.jsonl"), *_jsonl(P21_ROOT / "acceptance.jsonl"))
    with ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json") as repository:
        entities = {row["entity_id"]: row for row in repository.iter_entities()}
        facts = tuple(repository.iter_facts())
        stats = tuple(repository.iter_stats())
        acquisitions = tuple(repository.iter_acquisitions())
        for record in records:
            required = tuple(record["required_entity_ids"])
            filters = set(record.get("entity_type_filters") or ())
            for entity_id in (*required, *record["forbidden_entity_ids"]):
                assert entity_id in entities, (record["query_id"], entity_id)
            for entity_id in required:
                if filters:
                    assert entities[entity_id]["entity_type"] in filters, (record["query_id"], entity_id)
            for relationship_id in record["evidence_requirements"]["required_relationship_ids"]:
                relation = repository.get_relation(relationship_id)
                assert relation is not None, (record["query_id"], relationship_id)
                if record["evidence_requirements"]["relationship_mode"] == "confirmed_only":
                    assert relation.get("certainty") == "confirmed"
            allowed_types = set(record["evidence_requirements"]["evidence_types"])
            if not allowed_types:
                continue
            for entity_id in required:
                raw_rows = [
                    {"evidence_type": "chunk", **chunk}
                    for chunk in repository.chunks_for_entity(entity_id, limit=10000)
                ]
                raw_rows.extend(
                    {"evidence_type": "fact", **row}
                    for row in facts
                    if row.get("entity_id") == entity_id
                )
                raw_rows.extend(
                    {"evidence_type": "stat", **row}
                    for row in stats
                    if row.get("entity_id") == entity_id
                )
                raw_rows.extend(
                    {"evidence_type": "acquisition", **row}
                    for row in acquisitions
                    if row.get("entity_id") == entity_id
                )
                raw_rows.extend(
                    {"evidence_type": "relation", **row}
                    for row in repository.relations_for_entity(entity_id, limit=10000)
                )
                qualifying = [
                    row
                    for row in raw_rows
                    if evidence_contract_type(row) in allowed_types
                    and (row.get("sources") or row.get("source_refs") or row.get("source_ref"))
                ]
                assert len(qualifying) >= record["evidence_requirements"]["minimum_evidence_count"], (
                    record["query_id"], entity_id, allowed_types
                )

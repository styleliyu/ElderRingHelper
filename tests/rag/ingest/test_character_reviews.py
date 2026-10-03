from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.ingest import character_reviews as review_module
from elden_rag.ingest.character_reviews import CharacterReviewInputError, load_character_reviews


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def review_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    source_root = tmp_path / "data/sources/local"
    source_root.mkdir(parents=True)
    source_path = source_root / "GoodsCaption.fmg.xml"
    source_path.write_text('<fmg><entries><text id="1">Fixture actor A serves actor B.</text></entries></fmg>', encoding="utf-8")
    monkeypatch.setattr(review_module, "_ROOT", tmp_path)
    monkeypatch.setattr(review_module, "_LOCAL_TEXT", source_root.resolve())
    classifications = []
    candidates = []
    entities = []
    decisions = []
    for index in range(484):
        entity_id = f"er:npc:{index}"
        evidence = [f"fixture:{index}"]
        decision = {"entity_id": entity_id, "classification": "story_actor", "reason": "Fixture reviewed name", "evidence_ids": evidence}
        classifications.append(decision)
        candidates.append({**decision, "name_zh": f"角色{index}", "name_en": None, "entity_type": "character", "is_dlc": False,
                           "classification_review": "reviewed", "relation_review": "pending",
                           "classification_reason": decision["reason"], "classification_evidence_ids": evidence, "name_evidence_ids": evidence})
        entities.append(SimpleNamespace(entity_id=entity_id, name_zh=f"角色{index}", name_en=None, entity_type="character", is_dlc=False))
        decisions.append({"entity_id": entity_id, "review_status": "reviewed", "result": "unknown", "note": "Other relationships remain unknown within this limited review.", "evidence_ids": evidence, "reviewed_relation_ids": []})
    candidate_path = tmp_path / "candidates.jsonl"
    classification_path = tmp_path / "classifications.jsonl"
    candidate_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in candidates), encoding="utf-8")
    classification_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in classifications), encoding="utf-8")
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    _write(tmp_path / "summary.json", {"schema_version": "p10-character-directory-audit-v2", "candidate_count": 484,
           "classification_reviewed_count": 484, "relation_reviewed_count": 0, "candidates_sha256": sha(candidate_path), "classification_reviews_sha256": sha(classification_path)})
    source = {"source_file": "data/sources/local/GoodsCaption.fmg.xml", "source_record_id": "1",
              "source_text_sha256": hashlib.sha256(b"Fixture actor A serves actor B.").hexdigest()}
    edge = {"relationship_id": "rel:p10:fixture", "source_entity_id": "er:npc:0", "target_entity_id": "er:npc:1",
            "relationship_type": "serves", "relationship_category": "allegiance", "directionality": "directed",
            "assertion_type": "direct_fact", "certainty": "confirmed", "review_note": "Explicit fixture service.", **source}
    for decision in decisions[:2]:
        decision.update(result="evidenced_subset", reviewed_relation_ids=[edge["relationship_id"]])
    manifest = {"schema_version": 1, "records": [edge], "directory_review": {
        "schema_version": 1, "scope": "catalog_identity_and_selected_relationship_evidence", "relationship_coverage": "partial",
        "scope_note": "Bounded fixture review, not all plot relationships.", "candidates": decisions,
        "source_reviews": [{**source, "candidate_ids": ["er:npc:0", "er:npc:1"], "result": "accepted", "note": "Read explicit fixture."}],
    }}
    relation_path = tmp_path / "relations.json"
    _write(relation_path, manifest)
    return {"audit_root": tmp_path, "classification_path": classification_path, "relation_path": relation_path,
            "entities": entities, "existing_relation_ids": (), "manifest": manifest}


def _load(inputs: dict):
    return load_character_reviews(**{key: value for key, value in inputs.items() if key != "manifest"})


def test_reviews_bind_source_hashes_and_keep_unknown_decisions(review_inputs: dict) -> None:
    reviewed = _load(review_inputs)
    assert len(reviewed.directory_decisions) == 484
    assert reviewed.directory_decisions[2]["result"] == "unknown"
    assert reviewed.input_manifest["relationship_coverage"] == "partial"
    assert reviewed.relations[0]["source_text"] == "Fixture actor A serves actor B."
    assert reviewed.input_manifest["local_source_sha256"]


@pytest.mark.parametrize("corruption", ["source", "endpoint", "missing_candidate", "claim_complete", "unreviewed", "wrong_incidence", "fake_evidence", "duplicate_source"])
def test_rejects_unbound_or_incomplete_reviews(review_inputs: dict, corruption: str) -> None:
    manifest = review_inputs["manifest"]
    directory = manifest["directory_review"]
    if corruption == "source":
        manifest["records"][0]["source_text_sha256"] = "0" * 64
    elif corruption == "endpoint":
        manifest["records"][0]["target_entity_id"] = "er:npc:unknown"
    elif corruption == "missing_candidate":
        directory["candidates"].pop()
    elif corruption == "claim_complete":
        directory["relationship_coverage"] = "complete"
    elif corruption == "unreviewed":
        directory["candidates"][2]["review_status"] = "pending"
    elif corruption == "wrong_incidence":
        directory["candidates"][2].update(result="evidenced_subset", reviewed_relation_ids=["rel:p10:fixture"])
    elif corruption == "fake_evidence":
        directory["candidates"][2]["evidence_ids"] = ["invented"]
    else:
        directory["source_reviews"].append(dict(directory["source_reviews"][0]))
    _write(review_inputs["relation_path"], manifest)
    with pytest.raises(CharacterReviewInputError):
        _load(review_inputs)


def test_changed_classification_hash_rejected(review_inputs: dict) -> None:
    review_inputs["classification_path"].write_text("{}", encoding="utf-8")
    with pytest.raises(CharacterReviewInputError, match="input hash differs"):
        _load(review_inputs)

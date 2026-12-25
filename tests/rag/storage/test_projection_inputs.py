"""Compatibility checks for the records shared by ingestion and SQLite builds."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from elden_rag import ingest
from elden_rag.domain import linking, quest_projection
from elden_rag.ingest import entity_linking, quest_detail, quest_mentions, relation_candidates
from elden_rag.storage import detail_builder, sqlite_builder


def test_link_contracts_share_the_original_import_paths():
    assert entity_linking.EntityLink is linking.EntityLink
    assert entity_linking.LinkConflict is linking.LinkConflict
    assert entity_linking.LinkMethod is linking.LinkMethod
    assert entity_linking.LinkDiagnostic is ingest.LinkDiagnostic is linking.LinkDiagnostic
    assert entity_linking.LinkQualityReport is ingest.LinkQualityReport is linking.LinkQualityReport
    assert relation_candidates.RelationCandidate is ingest.RelationCandidate is linking.RelationCandidate
    assert sqlite_builder.LinkDiagnostic is linking.LinkDiagnostic
    assert sqlite_builder.LinkQualityReport is linking.LinkQualityReport
    assert sqlite_builder.RelationCandidate is linking.RelationCandidate


def test_link_validation_does_not_accept_conflicting_status_or_reversed_candidates():
    ids = {"chunk_id": "chunk:" + "a" * 32, "evidence_id": "evidence:" + "b" * 32}
    with pytest.raises(ValidationError, match="diagnostic status does not match"):
        linking.LinkDiagnostic(**ids, status="linked")
    with pytest.raises(ValidationError, match="distinct and sorted"):
        linking.RelationCandidate(
            **ids,
            candidate_id="relation-candidate:" + "c" * 32,
            source_entity_id="er:character:b",
            target_entity_id="er:character:a",
        )


def test_quest_contracts_keep_aliases_and_disabled_manifest():
    assert quest_mentions.QuestMentionRecord is quest_projection.QuestMentionRecord
    assert quest_detail.QuestDetailImport is ingest.QuestDetailImport is quest_projection.QuestDetailImport
    assert quest_detail.quest_record_visibility is ingest.quest_record_visibility
    assert detail_builder.QuestDetailImport is quest_projection.QuestDetailImport
    assert detail_builder.quest_record_visibility is quest_projection.quest_record_visibility
    record = quest_detail.QuestDetailImporter(None, required=False).load(entities=(), document_ids=())
    assert isinstance(record, quest_projection.QuestDetailImport)
    assert record.input_manifest == {"enabled": False, "counts": record.counts}
    assert quest_projection.QuestDetailImport(enabled=False).input_manifest == {"enabled": False}
    assert not record.all_records
    assert all(count == 0 for count in record.counts.values())

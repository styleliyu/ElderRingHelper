"""Compatibility checks for the records shared by ingestion and SQLite builds."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from elden_rag import ingest, storage
from elden_rag.domain import build_inputs, linking, quest_projection
from elden_rag.ingest import (
    character_reviews,
    entity_linking,
    manifest,
    p0_adapter,
    quest_detail,
    quest_mentions,
    relation_candidates,
)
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


def test_source_contracts_and_failure_types_keep_existing_aliases():
    assert manifest.InputFile is build_inputs.InputFile
    assert manifest.InputManifest is ingest.InputManifest is build_inputs.InputManifest
    assert manifest.RejectedRecord is build_inputs.RejectedRecord
    assert manifest.ImportReport is ingest.ImportReport is build_inputs.ImportReport
    assert p0_adapter.P0Snapshot is ingest.P0Snapshot is build_inputs.P0Snapshot
    assert character_reviews.CharacterReviews is build_inputs.CharacterReviews
    assert sqlite_builder.BuildInputError is storage.BuildInputError is build_inputs.BuildInputError
    assert storage.RecipeSQLiteBuilder is storage.CraftingSQLiteBuilder
    assert storage.build_recipe_sqlite is storage.build_crafting_sqlite


def test_injected_builders_do_not_import_ingestion():
    source = Path(__file__).resolve().parents[3] / "src"
    probe = dedent(
        """
        import sys
        from elden_rag.storage import DetailSQLiteBuilder, SQLiteBuilder
        from elden_rag.storage.sqlite_builder import ProjectionInputs

        inputs = ProjectionInputs(snapshot_reader=object, detail_reader=lambda **options: object())
        SQLiteBuilder(inputs=inputs)
        DetailSQLiteBuilder(inputs=inputs)
        assert "elden_rag.ingest" not in sys.modules
        assert ProjectionInputs.defaults().snapshot_reader.__name__ == "P0Adapter"
        """
    )
    subprocess.run([sys.executable, "-B", "-c", probe], cwd=source, check=True)


def test_explicit_snapshot_reader_keeps_the_p1_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    defaults = Mock(side_effect=AssertionError("unexpected default readers"))
    monkeypatch.setattr(sqlite_builder.ProjectionInputs, "defaults", defaults)
    snapshot = Mock()
    details = Mock()
    inputs = sqlite_builder.ProjectionInputs(snapshot, details)
    output = tmp_path / "output"
    with pytest.raises(storage.BuildInputError, match="missing P1-T5 assets"):
        storage.build_sqlite(
            tmp_path / "p0", tmp_path / "docs", tmp_path / "schema", tmp_path / "missing", output,
            include_pvp=True, inputs=inputs,
        )
    snapshot.assert_called_once_with(
        p0_root=tmp_path / "p0", documents_path=tmp_path / "docs",
        schema_path=tmp_path / "schema", include_pvp=True,
    )
    snapshot.return_value.load.assert_called_once_with()
    details.assert_not_called()
    defaults.assert_not_called()
    assert not output.exists()


def test_detail_reader_is_per_builder_and_allows_dataset_overrides(tmp_path: Path):
    factory = Mock(side_effect=ingest.DetailInputs)
    inputs = sqlite_builder.ProjectionInputs(ingest.P0Adapter, factory)
    first = storage.DetailSQLiteBuilder(inputs=inputs, contexts=("pve", "shared"))
    second = storage.RecipeSQLiteBuilder(inputs=inputs, recipe_edges_path=tmp_path / "edges.jsonl")
    assert factory.call_count == 2
    assert first.detail_importer.contexts == ("pve", "shared")
    assert first.recipe_importer is None
    assert first.quest_importer.root is None
    assert first.enemy_importer is None
    assert first.character_review_paths is None
    assert first.original_dialogue_root is None
    assert first.original_lore_root is None
    first.enrichment_path = tmp_path / "enrichments.json"
    assert first.detail_inputs.enrichment_path == first.enrichment_path
    assert second.enrichment_path is None
    recipe = second.recipe_importer
    assert recipe.recipe_edges_path == tmp_path / "edges.jsonl"
    assert recipe.recipes_path == ingest.RecipeImporter().recipes_path
    first.detail_importer = Mock()
    first.structured_importer = Mock()
    assert first.detail_inputs.detail_importer is first.detail_importer
    assert first.detail_inputs.structured_importer is first.structured_importer
    assert isinstance(second.detail_importer, ingest.DetailParamImporter)
    assert isinstance(second.structured_importer, ingest.StructuredDataImporter)
    with pytest.raises(ValueError, match="all three character review inputs"):
        storage.DetailSQLiteBuilder(character_audit_root=tmp_path)


@pytest.mark.parametrize(
    "failure, message",
    (
        ("recipe", "recipe import rejected 1 records.*first=r: invalid"),
        ("collision", "recipe supplements collide.*er:weapon:1"),
        ("param", "detail Param import rejected 1 records.*first=er:weapon:1: invalid"),
    ),
)
def test_rejected_detail_inputs_preserve_current_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str, message: str,
):
    current = tmp_path / "current-manifest.json"
    current.write_bytes(b'{"build_id":"previous"}')
    builder = storage.DetailSQLiteBuilder(output_root=tmp_path, include_crafting=failure != "param")
    entity = SimpleNamespace(entity_id="er:weapon:1")
    assets = SimpleNamespace(snapshot=SimpleNamespace(entities=(entity,)))
    monkeypatch.setattr(builder, "_load_assets", lambda: assets)
    rejected = SimpleNamespace(record_id="r", entity_id=entity.entity_id, reason="invalid")
    if failure == "param":
        builder.detail_importer = Mock()
        builder.detail_importer.load.return_value = SimpleNamespace(rejected=(rejected,))
    else:
        reader = builder.recipe_importer
        result = SimpleNamespace(
            rejected=(rejected,) if failure == "recipe" else (), supplemental_entities=(entity,),
        )
        monkeypatch.setattr(reader, "load", Mock(return_value=result))
    with pytest.raises(storage.BuildInputError, match=message):
        builder.build()
    assert current.read_bytes() == b'{"build_id":"previous"}'
    assert list(tmp_path.iterdir()) == [current]

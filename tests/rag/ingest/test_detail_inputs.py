"""Synthetic detail inputs exercise ordering, review gates and source provenance."""

from __future__ import annotations

from datetime import date
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.domain.build_inputs import BuildInputError, CharacterReviews
from elden_rag.domain.detail_mechanics import DetailImportResult, MechanicalRecord
from elden_rag.domain.structured_data import StructuredDataImportResult
from elden_rag.ingest import DetailInputs, projection_inputs
from elden_rag.ingest.character_reviews import CharacterReviewInputError


def _record(key: str) -> MechanicalRecord:
    return MechanicalRecord(
        record_id="detail:" + key * 32, entity_id="er:boss:1", context="shared",
        detail_kind="boss", game_version="test",
        source_refs=({
            "source_id": "sample", "table": "NpcParam", "record_id": key,
            "revision": "sha256:" + "a" * 64, "captured_at": "2026-01-01",
            "game_version": "test", "extractor_version": "fixture",
        },),
    )


def _readers(root: Path, **options) -> DetailInputs:
    inputs = DetailInputs(**options)
    common = {
        "game_version": "test", "source_manifest_sha256": "f" * 64,
        "table_hashes": {"sample": "a" * 64}, "table_rows": {"sample": 1},
    }
    mechanics = DetailImportResult(
        records=(_record("b"),), counts={"records": 1, "shared": 1},
        manifest={**common, "whitelist_version": "sample", "extractor_version": "fixture"},
    )
    inputs.detail_importer = SimpleNamespace(
        load=Mock(return_value=mechanics), contexts=("shared",), game_version="test",
        source_manifest_path=root / "manifest", table_paths=(root / "mech",),
        source_manifest={"canonical_source": {"sha256": "f" * 64}, "generated_at": "2026-05-07T08:00:00Z"},
    )
    inputs.structured_importer = SimpleNamespace(
        load=Mock(return_value=StructuredDataImportResult(manifest=common)),
        table_paths=(root / "mech", root / "facts"),
    )
    return inputs


def _snapshot():
    return SimpleNamespace(
        entities=(SimpleNamespace(entity_id="er:boss:1"),),
        documents=(SimpleNamespace(id="doc", text="synthetic"),),
        relationships=(SimpleNamespace(relationship_id="rel", source_entity_id="a", target_entity_id="b"),),
    )


def test_recipe_supplements_and_enemy_rows_merge_in_stable_order(tmp_path: Path):
    readers = _readers(tmp_path)
    added = SimpleNamespace(entity_id="er:ammo:9")
    readers.recipe_importer = SimpleNamespace(
        load=Mock(return_value=SimpleNamespace(rejected=(), supplemental_entities=(added,))),
        source_paths=(tmp_path / "recipe", tmp_path / "manifest"), source_refs=(),
    )
    readers.enemy_importer = SimpleNamespace(
        load=Mock(return_value=(_record("a"),)), source_paths=(tmp_path / "enemy",),
        input_manifest={"version": 1},
    )
    snapshot = _snapshot()
    result, paths = readers.load(snapshot)
    assert result.entities == (added, *snapshot.entities)
    readers.detail_importer.load.assert_called_once_with(entities=result.entities)
    readers.structured_importer.load.assert_called_once_with(entities=result.entities)
    readers.enemy_importer.load.assert_called_once_with(result.entities)
    assert result.detail.records == (_record("a"), _record("b"))
    assert result.detail.counts == {"records": 2, "shared": 1}
    assert result.enemy_manifest == {"version": 1}
    assert [p.name for p in paths] == ["manifest", "mech", "facts", "enemy", "recipe"]
    source = readers.local_source_ref()
    assert source.revision == "sha256:" + "f" * 64
    assert source.captured_at == date(2026, 5, 7)
    readers.detail_importer.source_manifest["generated_at"] = "unknown"
    assert readers.local_source_ref().captured_at == date(2026, 1, 1)


def test_character_review_inputs_bind_existing_relationships_and_preserve_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    readers = _readers(
        tmp_path, character_audit_root=tmp_path,
        character_classification_path=tmp_path / "classification", character_relation_path=tmp_path / "relation",
    )
    with pytest.raises(BuildInputError, match="invalid character review input") as error:
        readers.load(_snapshot())
    assert isinstance(error.value.__cause__, CharacterReviewInputError)
    review = CharacterReviews((), (), {"scope": "test"})
    load = Mock(return_value=review)
    monkeypatch.setattr(projection_inputs, "load_character_reviews", load)
    result, _ = readers.load(_snapshot())
    assert result.character_reviews is review
    assert tuple(load.call_args.kwargs["existing_relation_ids"]) == ("rel",)
    assert load.call_args.kwargs["existing_relation_endpoints"] == {"rel": ("a", "b")}


@pytest.mark.parametrize("enrich", [True, False])
def test_original_files_are_parsed_once_and_remain_in_source_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, enrich: bool,
):
    dialogue = [
        f"{table}{suffix}.fmg.xml"
        for table in ("TalkMsg", "EventTextForTalk") for suffix in ("", "_dlc01", "_dlc02")
    ]
    lore = ["GoodsCaption.fmg.xml", "GoodsName.fmg.xml"]
    for number, name in enumerate(dialogue + lore):
        (tmp_path / name).write_text(
            f'<fmg><entries><text id="{number}">line {number}</text></entries></fmg>', encoding="utf-8",
        )
    enriched = tmp_path / "enrichment.json"
    enriched.write_bytes(b"[]")
    readers = _readers(
        tmp_path, enrichment_path=enriched if enrich else None,
        original_dialogue_root=tmp_path, original_lore_root=tmp_path,
    )
    calls = {}
    for name in ("read_original_dialogue", "read_original_lore", "load_enrichments"):
        calls[name] = Mock(wraps=getattr(projection_inputs, name))
        monkeypatch.setattr(projection_inputs, name, calls[name])
    result, paths = readers.load(_snapshot())
    calls["read_original_dialogue"].assert_called_once_with(tmp_path)
    calls["read_original_lore"].assert_called_once_with(tmp_path)
    extras = [enriched.name] if enrich else []
    assert [p.name for p in paths] == ["manifest", *extras, *dialogue, *lore, "mech", "facts"]
    if not enrich:
        calls["load_enrichments"].assert_not_called()
        assert result.enrichment_manifest is None
        return
    docs = calls["load_enrichments"].call_args.kwargs["documents"]
    assert docs["doc"] == "synthetic"
    assert docs["game-zh:TalkMsg:0"] == "line 0"
    assert docs["game-zh:GoodsCaption:6"] == "line 6"
    for kind, filenames in (("dialogue", dialogue), ("lore", lore)):
        assert result.enrichment_manifest[f"original_{kind}_inputs"] == {
            name: sha256((tmp_path / name).read_bytes()).hexdigest() for name in filenames
        }

from __future__ import annotations

import json
import sqlite3
import struct
from pathlib import Path

import pytest

from elden_rag.ingest.goblin_map import decode_blob, HEAD
from elden_rag.ingest.entry_enrichment import load_enrichments
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


def blob(*, version=3, mask=0, x=1.0):
    return b"MFGD" + struct.pack("<HII", version, 1, 1) + b"\0" + HEAD.pack(1, mask, 0, 1, 0, 0, -1, -1, 0, 0, 42, x, 2.0, 0)


def test_decoder_preserves_lot_type_and_rejects_unsupported_or_truncated_data():
    row = decode_blob(blob())[0]
    assert row["lot_id"] == 42 and row["lot_type"] == 1
    for raw in (blob(version=4), blob()[:-1], blob() + b"x", blob(mask=1 << 25), blob(x=float("nan"))):
        with pytest.raises(ValueError):
            decode_blob(raw)


def section():
    return {"entity_id": "er:place:1", "section": {"kind": "geography", "availability": "partial",
        "context": {}, "source_refs": [{"source_id": "original"}], "data": {
        "links": [{"entity_id": "er:goods:1", "name": "物品", "relation": "item"}],
        "coverage_note": "仅含已核验场景"}}}


def test_import_rejects_orphans_duplicates_and_unsafe_source_urls(tmp_path):
    path = tmp_path / "input.json"
    path.write_text(json.dumps([section()]), encoding="utf-8")
    rows, manifest = load_enrichments(path, {"er:place:1", "er:goods:1"})
    assert len(rows) == 1 and manifest["visibility"] == "local_only"
    with pytest.raises(ValueError, match="unknown entity link"):
        load_enrichments(path, {"er:place:1"})
    path.write_text(json.dumps([section(), section()]), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_enrichments(path, {"er:place:1", "er:goods:1"})
    row = section()
    row["section"]["source_refs"][0]["url"] = "file:///private"
    path.write_text(json.dumps([row]), encoding="utf-8")
    with pytest.raises(ValueError, match="HTTPS"):
        load_enrichments(path, {"er:place:1", "er:goods:1"})


def test_repository_keeps_legacy_builds_and_public_profiles_empty():
    class Probe:
        _table_exists = DetailReadOnlyRepository._table_exists
        public_only = False
        build_id = "test"
        _connection = sqlite3.connect(":memory:")
    repo = Probe()
    assert DetailReadOnlyRepository.enrichments_for_entity(repo, "er:place:1") == ()
    repo._connection.execute("CREATE TABLE entry_enrichments(entity_id,build_id,kind,section_json,visibility)")
    repo._connection.execute("INSERT INTO entry_enrichments VALUES (?,?,?,?,?)", ("er:place:1", "test", "geography", json.dumps(section()["section"]), "local_only"))
    assert len(DetailReadOnlyRepository.enrichments_for_entity(repo, "er:place:1")) == 1
    repo.public_only = True
    assert DetailReadOnlyRepository.enrichments_for_entity(repo, "er:place:1") == ()
    repo._connection.close()


def test_dialogue_requires_original_document_text_and_bound_stage(tmp_path):
    row = {"entity_id": "er:npc:1", "section": {"kind": "reviewed_dialogue", "stages": [{
        "stage_id": "stage:1", "dialogue": {"dialogue_link_id": "review:1", "document_id": "doc:1",
            "speaker_attribution": "manual_review", "speaker": {"entity_id": "er:npc:1", "role": "character", "name_zh": "角色"},
            "listener_label": "玩家", "lines": [{"document_id": "doc:1", "text": "原文"}],
            "field_evidence": [{"evidence_id": "review:1", "field_path": "dialogue", "level": "guide"}]}}]}}
    path = tmp_path / "review.json"
    path.write_text(json.dumps([row]), encoding="utf-8")
    assert load_enrichments(path, {"er:npc:1"}, stages={"stage:1"}, documents={"doc:1": "原文"})[1]["records"] == 1
    with pytest.raises(ValueError, match="does not belong"):
        load_enrichments(path, {"er:npc:1"}, stages={"stage:1"}, documents={"doc:1": "原文"}, stage_owners={"stage:1": {"er:npc:2"}})
    with pytest.raises(ValueError, match="differs"):
        load_enrichments(path, {"er:npc:1"}, stages={"stage:1"}, documents={"doc:1": "改变后的原文"})
    with pytest.raises(ValueError, match="unbound"):
        load_enrichments(path, {"er:npc:1"}, stages=set(), documents={"doc:1": "原文"})


def test_archive_rejects_wrong_speaker_and_invented_option_response(tmp_path):
    dialogue = {"dialogue_link_id": "archive:1", "document_id": "doc:1", "speaker_attribution": "script",
                "speaker": {"entity_id": "er:npc:1", "role": "character", "name_zh": "角色"},
                "lines": [{"document_id": "doc:1", "text": "原文"}],
                "field_evidence": [{"evidence_id": "script:1", "field_path": "dialogue", "level": "game_script"}]}
    option = {"label": "答应", "label_document_id": "menu:1", "evidence_status": "unknown", "effect": "尚未核对"}
    row = {"entity_id": "er:npc:1", "section": {"kind": "dialogue_archive", "availability": "partial",
           "context": {}, "source_refs": [{"source_id": "original"}], "data": {"conversations": [dialogue], "menu_options": [option], "coverage_note": "脚本分支"}}}
    path = tmp_path / "archive.json"
    def read():
        path.write_text(json.dumps([row]), encoding="utf-8")
        return load_enrichments(path, {"er:npc:1", "er:npc:2"}, documents={"doc:1": "原文", "menu:1": "答应"})
    assert read()[1]["records"] == 1
    dialogue["speaker"]["entity_id"] = "er:npc:2"
    with pytest.raises(ValueError, match="bound speaker"):
        read()
    dialogue["speaker"]["entity_id"] = "er:npc:1"
    option["response"] = [{"document_id": "doc:1", "text": "虚构回复"}]
    with pytest.raises(ValueError, match="response differs"):
        read()


def test_biography_excerpt_must_come_from_bound_original(tmp_path):
    row = {"entity_id": "er:npc:1", "section": {"kind": "biography", "availability": "partial",
           "context": {}, "source_refs": [{"source_id": "original"}], "data": {"attribution": "游戏原文", "excerpts": [{"document_id": "item:1", "title": "物品", "text": "真实记述"}]}}}
    path = tmp_path / "bio.json"
    path.write_text(json.dumps([row]), encoding="utf-8")
    assert load_enrichments(path, {"er:npc:1"}, documents={"item:1": "一段真实记述。"})[1]["records"] == 1
    with pytest.raises(ValueError, match="bound original"):
        load_enrichments(path, {"er:npc:1"}, documents={"item:1": "另一段记述"})

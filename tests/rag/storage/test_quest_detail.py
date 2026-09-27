from __future__ import annotations

import json
import hashlib
import shutil
from pathlib import Path

from elden_rag.storage import DetailReadOnlyRepository, DetailSQLiteBuilder


REPO_ROOT = Path(__file__).resolve().parents[3]
P0_ROOT = REPO_ROOT / "data" / "p0"
DOCUMENTS = REPO_ROOT / "data" / "normalized" / "documents.jsonl"
P0_SCHEMA = REPO_ROOT / "schemas" / "p0.schema.json"
RAG_BUILD = REPO_ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"
QUEST_ROOT = REPO_ROOT / "artifacts" / "rag" / "p9-questlines-p3-t3-check"


def test_p3_quest_projection_is_stored_and_read_in_order(tmp_path: Path) -> None:
    quest_root = tmp_path / "quest-input"
    shutil.copytree(QUEST_ROOT, quest_root)
    stage = next(json.loads(line) for line in (quest_root / "quest_stages.jsonl").read_text(encoding="utf-8").splitlines()
        if json.loads(line)["stage_id"] == "er:quest:latenna:stage:s4")
    text = stage["next_zh"]
    label = "古龙岩失色锻造石"
    start = text.index(label)
    mention = {"stage_id": stage["stage_id"], "field_path": "next_zh", "start": start, "end": start + len(label),
        "label": label, "entity_id": "er:goods:10168", "mapping_status": "mapped",
        "evidence_ids": [item["evidence_id"] for item in stage["field_evidence"] if item["field_path"] == "next_zh"],
        "review_status": "reviewed", "text_sha256": hashlib.sha256(text.encode()).hexdigest()}
    (quest_root / "quest_mentions.jsonl").write_text(json.dumps(mention, ensure_ascii=False) + "\n", encoding="utf-8")
    result = DetailSQLiteBuilder(
        p0_root=P0_ROOT,
        documents_path=DOCUMENTS,
        schema_path=P0_SCHEMA,
        rag_build_dir=RAG_BUILD,
        output_root=tmp_path / "detail",
        quest_root=quest_root,
    ).build()

    assert result.manifest.counts["questlines"] == 41
    assert result.manifest.counts["quest_stages"] == 404
    assert result.manifest.counts["quest_transitions"] == 404
    assert result.manifest.counts["quest_dialogue_links"] == 0
    assert result.manifest.quest_input_manifest is not None
    assert str(QUEST_ROOT) not in json.dumps(result.manifest.model_dump(mode="json"))

    with DetailReadOnlyRepository.open_current(tmp_path / "detail") as repository:
        assert repository.quest_mentions_for_stage(stage["stage_id"]) == (mention,)
        assert repository.counts()["quest_mentions"] == 1
        assert repository.questline_storage_status() == "available"
        assert repository.questline_status_for_character("er:npc:122000") == "available"
        questlines = repository.questlines_for_character("er:npc:122000")
        assert [row["quest_id"] for row in questlines] == ["er:quest:alexander"]
        stages = repository.quest_stages_for_quest(questlines[0]["quest_id"])
        assert [row["display_order"] for row in stages] == sorted(
            row["display_order"] for row in stages
        )
        assert stages[0]["field_evidence"][0]["level"] in {
            "guide",
            "reviewed_derivation",
            "unknown",
        }
        transitions = repository.quest_transitions_for_quest(questlines[0]["quest_id"])
        assert transitions
        assert all(row["from_stage_id"].startswith("er:quest:alexander:stage:") for row in transitions)


def test_old_schema_v2_database_without_quest_tables_is_readable() -> None:
    output_root = REPO_ROOT / "artifacts" / "detail-v2"
    with DetailReadOnlyRepository.open_current(output_root) as repository:
        assert repository.questline_storage_status() == "unavailable"
        assert repository.questline_status_for_character("er:npc:122000") == "unavailable"
        assert repository.questlines_for_character("er:npc:122000") == ()
        assert "questlines" not in repository.counts()

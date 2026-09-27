from copy import deepcopy
import hashlib
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from elden_rag.domain.entry_detail import QuestMention
from elden_rag.ingest.quest_detail import QuestDetailImporter, QuestDetailImportError
from elden_rag.ingest.quest_mentions import QuestMentionRecord


TEXT = "  🐺前往测试地点。  "
EVIDENCE = {"evidence_id": "text", "field_path": "next_zh", "level": "guide", "source_refs": [{"source_id": "guide"}]}


def _fixture():
    stage = {"stage_id": "er:quest:test:stage:s1", "next_zh": TEXT, "field_evidence": [EVIDENCE]}
    entity = {"entity_id": "er:place:1", "entity_type": "location", "name_zh": "测试地点", "aliases": []}
    record = {"stage_id": stage["stage_id"], "field_path": "next_zh", "start": 5, "end": 9,
        "label": "测试地点", "entity_id": entity["entity_id"], "mapping_status": "mapped",
        "evidence_ids": ["text"], "text_sha256": hashlib.sha256(TEXT.encode()).hexdigest(), "review_status": "reviewed"}
    return stage, entity, record


def _model(value):
    return SimpleNamespace(**value, model_dump=lambda **kwargs: value)


def test_exact_emoji_span_and_unchanged_whitespace_are_validated():
    stage, entity, record = _fixture()
    QuestDetailImporter._validate_mentions((QuestMentionRecord(**record),), (_model(stage),), (_model(entity),))
    assert TEXT[record["start"]:record["end"]] == record["label"]


@pytest.mark.parametrize("case", ["stale", "offset", "missing", "ambiguous", "unrelated_evidence", "unknown", "overlap"])
def test_invalid_reviewed_spans_are_rejected(case):
    stage, entity, record = _fixture()
    entities = [_model(entity)]
    if case == "stale":
        stage["next_zh"] += "改动"
    elif case == "offset":
        record.update(start=6, end=10)
    elif case == "missing":
        entities = []
    elif case == "ambiguous":
        entities.append(_model({**entity, "entity_id": "er:place:2"}))
    elif case == "unrelated_evidence":
        stage["field_evidence"].append({**EVIDENCE, "evidence_id": "other", "field_path": "recap_zh"})
        record["evidence_ids"] = ["other"]
    elif case == "unknown":
        stage["field_evidence"] = [{**EVIDENCE, "level": "unknown"}]
    mentions = [QuestMentionRecord(**record)]
    if case == "overlap":
        mentions.append(mentions[0])
    with pytest.raises(QuestDetailImportError):
        QuestDetailImporter._validate_mentions(mentions, (_model(stage),), entities)


def test_unreviewed_or_unresolved_target_cannot_be_published():
    _, _, record = _fixture()
    with pytest.raises(ValidationError):
        QuestMentionRecord(**{**record, "review_status": "pending"})
    with pytest.raises(ValidationError):
        QuestMention(**{key: value for key, value in {**record, "mapping_status": "ambiguous"}.items() if key in QuestMention.model_fields})


def test_nested_condition_span_has_its_own_text_evidence():
    stage, entity, record = _fixture()
    nested = deepcopy(EVIDENCE)
    nested.update(evidence_id="condition", field_path="summary_zh")
    stage["conditions"] = [{"summary_zh": TEXT, "field_evidence": [nested]}]
    record.update(field_path="conditions.0.summary_zh", evidence_ids=["condition"])
    QuestDetailImporter._validate_mentions((QuestMentionRecord(**record),), (_model(stage),), (_model(entity),))

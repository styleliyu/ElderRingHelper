"""A readable route supplements a link only while the visible steps still agree."""
from dataclasses import replace
from hashlib import sha256

import pytest

from elden_rag.application import quest_directions as directions
from elden_rag.domain.entry_detail import (
    DetailSourceRef, EntryDetail, EntryIdentity, QuestEntityLink, QuestEvidence,
    QuestRewardData, QuestStageData, QuestlineData, QuestlineSection,
)
from elden_rag.domain.p0 import QuestRewardRef, QuestStage, Questline
from elden_rag.storage.quest_rewards import RewardBinding


ACTOR, ITEM = "er:npc:42", "er:goods:8"
QUEST, STEP = "er:quest:route", "er:quest:route:stage:s2"
REF = "er:quest-reward:route:stage:s2:goods:8"


def _evidence(path="next_zh", source="questpath_lang_zh_cn"):
    return QuestEvidence(
        evidence_id=path, field_path=path, level="guide", source_refs=(DetailSourceRef(source_id=source),),
    )


@pytest.fixture
def route(monkeypatch):
    digest = sha256('[["出发","先交谈"],["拾取",null]]'.encode()).hexdigest()
    review = directions._Review(ACTOR, (ITEM,), 1, digest, "在桥边交谈后拾取。", "Speak at the bridge, then collect.")
    monkeypatch.setitem(directions._REVIEWS, STEP, review)
    row = RewardBinding(
        quest=Questline.model_construct(quest_id=QUEST, scope="base_game"),
        stage=QuestStage.model_construct(stage_id=STEP, display_order=2, script_verification_status="unverified"),
        character_id=ACTOR, member_type="item", review_owner=None, branches=(), checks=(),
        reward=QuestRewardRef.model_construct(reward_ref_id=REF, entity_id=ITEM, amount=2, mapping_status="mapped"),
    )
    link = QuestRewardData(
        reward_ref_id=REF, amount=2, mapping_status="mapped",
        entity=QuestEntityLink(entity_id=ITEM, name_zh="物品", role="reward"),
    )
    first = QuestStageData(
        stage_id=QUEST + ":stage:s1", display_order=1, script_verification_status="unverified",
        next_zh="出发", warning_zh="先交谈", field_evidence=(_evidence(), _evidence("warning_zh")),
    )
    last = QuestStageData(
        stage_id=STEP, display_order=2, script_verification_status="unverified",
        next_zh="拾取", field_evidence=(_evidence(),), rewards=(link,),
    )
    article = QuestlineData(
        quest_id=QUEST, scope="base_game", stages=(first, last),
        characters=(QuestEntityLink(entity_id=ACTOR, name_zh="人物", role="character"),),
    )
    return row, article


def _resolve(row, article, *, build="current", availability="available"):
    def read(request):
        assert request.entity_id == ACTOR and request.include == ("questline",)
        return EntryDetail.model_construct(
            profile="local-full", build_id=build,
            entry=EntryIdentity.model_construct(entity_type="character", entity_id=ACTOR),
            sections=(QuestlineSection.model_construct(data=article, availability=availability),),
        )
    return directions.reviewed_directions(row, read, "current")


def test_reviewed_route_uses_only_the_matched_article(route):
    row, article = route
    found = _resolve(row, article)
    assert found.model_dump() == {"zh": "在桥边交谈后拾取。", "en": "Speak at the bridge, then collect."}
    assert _resolve(row, article.model_copy(update={"stages": tuple(reversed(article.stages))})) == found
    assert _resolve(row, article, build="other") is None
    assert _resolve(row, article, availability="unavailable") is None
    assert _resolve(row, article.model_copy(update={"scope": "dlc"})) is None
    assert _resolve(row, article.model_copy(update={"characters": ()})) is None
    assert _resolve(row, article.model_copy(update={"stages": article.stages[1:]})) is None
    assert _resolve(replace(row, character_id="er:npc:7"), article) is None
    assert _resolve(replace(row, reward=row.reward.model_copy(update={"entity_id": "er:goods:9"})), article) is None
    assert _resolve(replace(row, stage=row.stage.model_copy(update={"script_verification_status": "conflicted"})), article) is None


@pytest.mark.parametrize("edit", [
    {"next_zh": "改变路径"}, {"warning_zh": None}, {"warning_zh": "改为战斗"},
    {"stage_id": QUEST + ":stage:fork"}, {"display_order": 2}, {"script_verification_status": "conflicted"},
    {"field_evidence": (_evidence(),)},
    {"field_evidence": (_evidence(), _evidence("warning_zh", "other"))},
    {"field_evidence": (_evidence(), _evidence("warning_zh"), _evidence(source="other"))},
])
def test_changed_preconditions_do_not_reuse_directions(route, edit):
    row, article = route
    first, last = article.stages
    assert _resolve(row, article.model_copy(update={"stages": (first.model_copy(update=edit), last)})) is None


@pytest.mark.parametrize("edit", [
    {"amount": 3}, {"mapping_status": "ambiguous"}, {"entity": None}, {"reward_ref_id": REF + ":other"},
    {"entity": QuestEntityLink(entity_id=ITEM, name_zh="地点", role="location")},
    {"entity": QuestEntityLink(entity_id="er:goods:9", name_zh="物品", role="reward")},
])
def test_route_does_not_cross_a_different_reward_binding(route, edit):
    row, article = route
    first, last = article.stages
    link = last.rewards[0].model_copy(update=edit)
    changed = last.model_copy(update={"rewards": (link,)})
    assert _resolve(row, article.model_copy(update={"stages": (first, changed)})) is None

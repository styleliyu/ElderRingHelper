from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from elden_rag.application.entry_detail_service import EntryDetailService


SOURCE = {
    "source_id": "quest-guide",
    "kind": "fact",
    "revision": "r1",
    "captured_at": "2026-09-20",
    "game_version": None,
    "license": "MIT",
    "usage_restrictions": "guide only",
}


def _evidence(field_path: str, level: str = "guide") -> dict[str, Any]:
    return {
        "evidence_id": f"er:quest-evidence:fixture.{field_path.replace('_', '-')}",
        "field_path": field_path,
        "level": level,
        "note": None,
        "source_refs": [SOURCE],
    }


def _character_response() -> Any:
    entity = {
        "entity_id": "er:npc:1",
        "game_id": "Fixture:Npc:1",
        "entity_type": "character",
        "subcategory": "character",
        "name_zh": "测试角色",
        "name_en": "Fixture NPC",
        "identity_id": None,
        "form_id": None,
        "identity_primary": True,
        "is_dlc": False,
        "description": None,
        "verification_status": "verified_by_game_id",
        "source_refs": [SOURCE],
    }
    return SimpleNamespace(
        build_id="fixture-build",
        profile="local-full",
        repository=None,
        get_entity=lambda requested_id: SimpleNamespace(
            build_id="fixture-build",
            status="found",
            entity={**entity, "entity_id": requested_id},
            aliases=[],
            facts=[],
            stats=[],
            acquisitions=[],
            evidence=[],
            relations=[],
            related_entities=[],
        ),
    )


def _quest_repository(status: str = "available") -> Any:
    quest = {
        "quest_id": "er:quest:fixture",
        "name_zh": "测试角色的任务",
        "name_en": "Fixture Quest",
        "character_names": ["测试角色", "Fixture NPC"],
        "character_entity_ids": ["er:npc:1"],
        "scope": "base_game",
        "source_refs": [SOURCE],
        "field_evidence": [_evidence("scope")],
    }
    stage = {
        "stage_id": "er:quest:fixture:stage:start",
        "quest_id": "er:quest:fixture",
        "display_order": 1,
        "title_zh": "开始",
        "title_en": "Start",
        "recap_zh": None,
        "recap_en": None,
        "next_zh": "前往地点",
        "next_en": "Visit the location",
        "hint_zh": None,
        "hint_en": None,
        "warning_zh": None,
        "warning_en": None,
        "conditions": [
            {
                "condition_id": "er:quest-condition:fixture.start",
                "condition_type": "guide_instruction",
                "summary_zh": "找到角色",
                "summary_en": "Find the character",
                "operator": "unknown",
                "expected_value": None,
                "field_evidence": [_evidence("summary_zh")],
            }
        ],
        "state_changes": [],
        "location_names": ["测试地点"],
        "location_entity_ids": ["er:place:1"],
        "rewards": [
            {
                "reward_ref_id": "er:quest-reward:fixture.item",
                "entity_id": "er:goods:1",
                "name_zh": "测试奖励",
                "name_en": "Fixture Reward",
                "amount": 2,
                "mapping_status": "mapped",
                "field_evidence": [_evidence("mapping_status")],
            }
        ],
        "script_verification_status": "unverified",
        "source_refs": [SOURCE],
        "field_evidence": [_evidence("display_order"), _evidence("script_verification_status")],
    }
    transition = {
        "transition_id": "er:quest-transition:fixture.branch",
        "quest_id": "er:quest:fixture",
        "from_stage_id": stage["stage_id"],
        "to_stage_id": None,
        "transition_type": "terminal",
        "condition_ids": [],
        "branch_group": None,
        "label_zh": "结束",
        "label_en": "End",
        "source_refs": [SOURCE],
        "field_evidence": [_evidence("transition_type")],
    }

    repository = SimpleNamespace(
        public_only=False,
        manifest={"release_id": "fixture-release"},
        questline_status_for_character=(
            (lambda entity_id: (_ for _ in ()).throw(RuntimeError("storage failure")))
            if status == "error"
            else (lambda entity_id: status)
        ),
        questlines_for_character=lambda entity_id: (quest,),
        quest_stages_for_quest=lambda quest_id: (stage,),
        quest_transitions_for_quest=lambda quest_id: (transition,),
        quest_dialogue_links_for_quest=lambda quest_id: (),
        get_entities_many=lambda entity_ids: {
            "er:npc:1": {
                "entity_id": "er:npc:1",
                "name_zh": "测试角色",
                "name_en": "Fixture NPC",
            },
            "er:place:1": {
                "entity_id": "er:place:1",
                "name_zh": "测试地点",
                "name_en": "Fixture Place",
            },
            "er:goods:1": {
                "entity_id": "er:goods:1",
                "name_zh": "测试奖励",
                "name_en": "Fixture Reward",
            },
        },
    )
    response = _character_response()
    response.repository = repository
    return response


def test_partial_questline_detail_keeps_order_links_and_evidence() -> None:
    detail = EntryDetailService(_quest_repository()).get_detail("er:npc:1")

    section = next(item for item in detail.sections if item.kind == "questline")
    assert section.availability == "partial"
    assert section.data is not None
    assert [stage.stage_id for stage in section.data.stages] == [
        "er:quest:fixture:stage:start"
    ]
    stage = section.data.stages[0]
    assert stage.locations[0].entity_id == "er:place:1"
    assert stage.rewards[0].entity is not None
    assert stage.rewards[0].entity.entity_id == "er:goods:1"
    assert stage.transitions[0].transition_type == "terminal"
    assert stage.conditions[0].field_evidence[0].level == "guide"
    assert section.data.field_evidence[0].level == "guide"
    assert '"path"' not in section.model_dump_json()


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("empty", "empty"),
        ("restricted", "restricted"),
        ("unavailable", "unavailable"),
        ("error", "error"),
    ],
)
def test_questline_detail_statuses_are_not_collapsed(status: str, expected: str) -> None:
    section = next(
        item
        for item in EntryDetailService(_quest_repository(status)).get_detail("er:npc:1").sections
        if item.kind == "questline"
    )
    assert section.availability == expected
    assert section.data is None


def test_old_detail_service_without_questline_reader_is_unavailable() -> None:
    response = _character_response()
    response.repository = SimpleNamespace(public_only=False, manifest={})
    section = next(
        item
        for item in EntryDetailService(response).get_detail("er:npc:1").sections
        if item.kind == "questline"
    )
    assert section.availability == "unavailable"
    assert section.data is None

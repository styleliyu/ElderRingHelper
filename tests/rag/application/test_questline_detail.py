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
        quest_enabled=True,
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


@pytest.mark.parametrize("status", ["available", "empty", "unavailable", "error"])
@pytest.mark.parametrize("include", [None, ("questline",)])
def test_disabled_questline_omits_even_explicit_section_without_reading(status, include):
    service = _quest_repository(status)
    service.quest_enabled = False
    def forbidden(*args):
        pytest.fail("disabled feature read the quest repository")
    service.repository.questline_status_for_character = forbidden
    request = {"entity_id": "er:npc:1"}
    if include is not None:
        request["include"] = include
    detail = EntryDetailService(service).get_detail(request)
    assert all(section.kind != "questline" for section in detail.sections)
    assert "er:quest:fixture" not in detail.model_dump_json()


def test_absent_master_switch_defaults_to_disabled():
    service = _character_response()
    del service.quest_enabled
    detail = EntryDetailService(service).get_detail("er:npc:1")
    assert all(section.kind != "questline" for section in detail.sections)


@pytest.mark.parametrize("enabled", [False, True])
def test_rest_and_mcp_share_the_quest_gate(enabled):
    import asyncio
    from fastapi.testclient import TestClient
    from mcp import Client
    from elden_rag.application import KnowledgeFacade
    from elden_rag.interfaces.api import create_app
    from elden_rag.interfaces.mcp import create_mcp_server

    service = _quest_repository()
    service.quest_enabled = enabled
    facade = KnowledgeFacade(service)
    request = {"entity_id": "er:npc:1", "include": ["questline"]}
    with TestClient(create_app(facade=facade, detail_enabled=True, mcp_enabled=False)) as client:
        response = client.get("/v1/entries/er:npc:1/detail", params={"include": "questline"})
        assert response.status_code == 200
        assert any(s["kind"] == "questline" for s in response.json()["sections"]) is enabled

    async def call():
        async with Client(create_mcp_server(facade)) as client:
            return await client.call_tool("get_entry_detail", {"request": request})
    result = asyncio.run(call())
    assert not result.is_error
    assert any(s["kind"] == "questline" for s in result.structured_content["data"]["sections"]) is enabled

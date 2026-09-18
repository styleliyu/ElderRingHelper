from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from elden_rag.application.entry_detail_service import (
    EntryDetailNotFound,
    EntryDetailService,
)
from elden_rag.application import (
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
    SearchService,
)
from elden_rag.domain.entry_detail import (
    EntryDetailRequest,
    WeaponSection,
)


def _response(
    entity_type: str,
    *,
    entity_id: str = "er:fixture:1",
    subcategory: str | None = None,
    profile: str = "local-full",
    public_only: bool = False,
    stats: list[dict[str, Any]] | None = None,
    acquisition_region: str | None = None,
    acquisition_location: str | None = None,
    place_names: dict[str, str] | None = None,
) -> Any:
    entity = {
        "entity_id": entity_id,
        "game_id": "Fixture:1",
        "entity_type": entity_type,
        "subcategory": subcategory or entity_type,
        "name_zh": "测试词条",
        "name_en": "Fixture Entry",
        "identity_id": None,
        "form_id": None,
        "identity_primary": False,
        "is_dlc": False,
        "description": None,
        "verification_status": "verified_by_game_id",
        "source_refs": [
            {
                "source_id": "local-source",
                "path": "D:/private/source.json",
                "record_ids": ["private-row"],
                "revision": "v1",
                "game_version": "1.17.1",
            }
        ],
    }
    return SimpleNamespace(
        build_id="fixture-build",
        profile=profile,
        repository=SimpleNamespace(
            public_only=public_only,
            manifest={
                "manifest_sha256": "a" * 64,
                "release_id": "fixture-release",
            },
            find_entities_by_name=lambda name, limit=50: (
                [
                    {
                        "entity_type": "location",
                        "name_en": name,
                        "name_zh": (place_names or {})[name],
                    }
                ]
                if name in (place_names or {})
                else []
            ),
        ),
        get_entity=lambda requested_id: SimpleNamespace(
            build_id="fixture-build",
            status="found",
            entity={**entity, "entity_id": requested_id},
            aliases=[{"alias": "Fixture"}],
            facts=[
                {
                    "fact_id": "fact:fixture",
                    "fact_type": "theme_tag",
                    "include_in_build": False,
                }
            ],
            stats=stats or [],
            acquisitions=[
                {
                    "acquisition_id": "acq:fixture",
                    "acquisition_type": "pickup",
                    "region": acquisition_region,
                    "location": acquisition_location,
                    "is_repeatable": False,
                    "requirements": {},
                    "source_refs": entity["source_refs"],
                }
            ],
            evidence=[
                {
                    "evidence_id": "evidence:fixture",
                    "evidence_type": "chunk",
                    "text": "fixture evidence",
                    "source_refs": entity["source_refs"],
                }
            ],
            relations=[],
            related_entities=[],
        ),
    )


@pytest.mark.parametrize(
    ("entity_type", "expected_kind", "expected_section"),
    [
        ("weapon", "weapon", "weapon"),
        ("armor", "armor", "armor"),
        ("sorcery", "sorcery", "spell"),
        ("character", "character", "relationship_summary"),
        ("material", "material", "material"),
        ("location", "location", "location"),
        ("item", "item", "evidence"),
        ("unrecognised_type", "unknown", "generic"),
    ],
)
def test_existing_entity_projection_routes_to_typed_sections(
    entity_type: str,
    expected_kind: str,
    expected_section: str,
) -> None:
    fake = _response(entity_type)
    detail = EntryDetailService(fake).get_detail("er:fixture:1")

    assert detail.entry.detail_kind == expected_kind
    assert expected_section in {section.kind for section in detail.sections}
    assert detail.sections[0].kind == "overview"
    assert detail.build_id == "fixture-build"
    assert detail.data_version == "sha256:" + "a" * 64


def test_existing_numeric_and_boolean_values_are_not_treated_as_missing() -> None:
    fake = _response(
        "weapon",
        stats=[
            {
                "game_version": "1.17.1",
                "context": "shared",
                "damage_types": {"physical": 0},
                "requirements": {"strength": 0},
                "weight": 0,
                "upgrade_level": 0,
                "source_refs": [{"source_id": "numeric-source", "revision": "v1"}],
            }
        ],
    )
    detail = EntryDetailService(fake).get_detail(
        EntryDetailRequest(entity_id="er:fixture:1")
    )
    section = next(item for item in detail.sections if item.kind == "weapon")
    assert isinstance(section, WeaponSection)
    assert section.availability == "available"
    assert section.data is not None
    stat = section.data.stats[0]
    assert stat.damage_types == {"physical": 0}
    assert stat.requirements == {"strength": 0}
    assert stat.weight == 0.0
    assert stat.upgrade_level == 0

    acquisition = next(item for item in detail.sections if item.kind == "acquisition")
    assert acquisition.data is not None
    assert acquisition.data.records[0].is_repeatable is False
    assert acquisition.data.records[0].requirements == {}


def test_weapon_capabilities_and_player_contexts_come_from_available_rows() -> None:
    fake = _response(
        "weapon",
        stats=[
            {
                "game_version": "1.17.1",
                "context": "shared",
                "upgrade_level": 0,
                "affinity": "standard",
                "damage_types": {"physical": 100},
                "weight": 10,
                "source_refs": [{"source_id": "shared"}],
            },
            {
                "game_version": "1.17.1",
                "context": "pve",
                "upgrade_level": 0,
                "affinity": "standard",
                "damage_types": {"physical": 120},
                "source_refs": [{"source_id": "pve"}],
            },
            {
                "game_version": "1.17.1",
                "context": "pvp",
                "upgrade_level": 0,
                "affinity": "keen",
                "damage_types": {"physical": 90},
                "source_refs": [{"source_id": "pvp"}],
            },
        ],
    )

    detail = EntryDetailService(fake).get_detail(
        EntryDetailRequest(entity_id="er:fixture:1", context="pve")
    )
    weapon = next(section for section in detail.sections if section.kind == "weapon")
    assert weapon.data is not None
    assert weapon.data.supports_affinity is True
    assert weapon.data.available_affinities == ("keen", "standard")
    assert weapon.data.available_contexts == ("shared", "pve", "pvp")
    assert len(weapon.data.stats) == 1
    assert weapon.data.stats[0].damage_types == {"physical": 120}
    assert weapon.data.stats[0].weight == 10


def test_acquisition_projects_chinese_first_with_original_location_preserved() -> None:
    fake = _response(
        "weapon",
        acquisition_region="Liurnia",
        acquisition_location=(
            "Liurnia :: Dark Moon Greatsword - near Cathedral of Manus Celes"
        ),
        place_names={"Cathedral of Manus Celes": "玛努斯·瑟利斯大教堂"},
    )

    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    section = next(item for item in detail.sections if item.kind == "acquisition")
    assert section.data is not None
    acquisition = section.data.records[0]
    assert acquisition.region_zh == "湖之利耶尼亚"
    assert acquisition.location_zh == "玛努斯·瑟利斯大教堂附近"
    assert acquisition.location == (
        "Liurnia :: Dark Moon Greatsword - near Cathedral of Manus Celes"
    )


def test_aliases_exclude_formal_names_and_normalized_duplicates() -> None:
    values = EntryDetailService._aliases(
        {
            "aliases": [
                {"alias": "测试词条"},
                {"alias": "Fixture Entry"},
                {"alias": "月之剑"},
                {"alias": "月 之 剑"},
            ]
        },
        {
            "name_zh": "测试词条",
            "name_en": "Fixture Entry",
            "aliases": ["fixture-entry", "别称"],
        },
    )

    assert values == ("别称", "月之剑")


def test_evidence_explains_owner_language_source_and_navigation() -> None:
    fake = _response("weapon")
    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    section = next(item for item in detail.sections if item.kind == "evidence")
    assert section.data is not None
    item = section.data.items[0]

    assert item.title == "所属词条待确认 · 游戏内文本（英文）"
    assert item.language == "en"
    assert item.evidence_kind == "游戏内文本"
    assert item.source_summary == "英文文本资料 · 记录 private-row"
    assert item.context_excerpt == "fixture evidence"
    assert item.related_entities[0].entity_id == "er:fixture:1"


def test_evidence_resolves_variant_owner_deduplicates_text_and_explains_source() -> None:
    fake = _response("weapon", entity_id="er:weapon:greatsword")
    fake.repository.entities_for_chunk = lambda chunk_id, limit=12: (
        {
            "entity_id": "er:weapon:gargoyle-greatsword",
            "entity_type": "weapon",
            "name_zh": "石像鬼大剑",
            "name_en": "Gargoyle's Greatsword",
        },
    )
    original_get = fake.get_entity

    def get_entity(entity_id: str) -> Any:
        response = original_get(entity_id)
        sources = [
            {
                "source_id": "game-text",
                "dataset": "elden-ring-msg",
                "table": "WeaponName.fmg+WeaponCaption.fmg",
                "file": "zhocn/item.msgbnd.dcx.json",
                "record_ids": ["3190200"],
            }
        ]
        response.evidence = [
            {
                "evidence_id": "evidence:keen",
                "chunk_id": "chunk:keen",
                "evidence_type": "chunk",
                "text": "锋利石像鬼大剑\n\n同一段武器说明。",
                "source_refs": sources,
            },
            {
                "evidence_id": "evidence:lightning",
                "chunk_id": "chunk:lightning",
                "evidence_type": "chunk",
                "text": "雷电石像鬼大剑\n\n同一段武器说明。",
                "source_refs": sources,
            },
        ]
        return response

    fake.get_entity = get_entity
    detail = EntryDetailService(fake).get_detail("er:weapon:greatsword")
    section = next(item for item in detail.sections if item.kind == "evidence")
    assert section.data is not None
    assert len(section.data.items) == 1
    item = section.data.items[0]
    assert item.title == "石像鬼大剑 · 物品说明（简体中文）"
    assert item.related_entities[0].entity_id == "er:weapon:gargoyle-greatsword"
    assert item.related_entities[0].role == "证据所属词条"
    assert item.variant_labels == ("锋利", "雷电")
    assert item.merged_evidence_count == 2
    assert item.source_summary == "游戏内简体中文文本 · 武器名称与说明 · 记录 3190200"


def test_dialogue_evidence_marks_complete_text_and_record_count() -> None:
    fake = _response("character", entity_id="er:npc:ranni")
    original_get = fake.get_entity

    def get_entity(entity_id: str) -> Any:
        response = original_get(entity_id)
        response.evidence = [
            {
                "evidence_id": "evidence:dialogue",
                "chunk_id": "chunk:dialogue",
                "evidence_type": "chunk",
                "text": "第一句。\n第二句。\n第三句。",
                "source_refs": [
                    {
                        "source_id": "talk",
                        "dataset": "elden-ring-msg",
                        "table": "TalkMsg.fmg",
                        "file": "zhocn/menu.msgbnd.dcx.json",
                        "record_ids": ["100", "110", "120"],
                    }
                ],
            }
        ]
        return response

    fake.get_entity = get_entity
    detail = EntryDetailService(fake).get_detail("er:npc:ranni")
    section = next(item for item in detail.sections if item.kind == "evidence")
    assert section.data is not None
    item = section.data.items[0]
    assert item.complete_text is True
    assert item.evidence_kind == "对话片段"
    assert item.text == "第一句。\n第二句。\n第三句。"
    assert item.source_summary == "游戏内简体中文对话 · 角色台词 · 3 条连续记录"


def test_public_profile_restricts_mechanics_without_local_fields() -> None:
    fake = _response(
        "weapon",
        profile="public-demo",
        public_only=True,
        stats=[
            {
                "game_version": "1.17.1",
                "context": "shared",
                "damage_types": {"physical": 99},
                "source_refs": [{"source_id": "local-param", "path": "D:/private"}],
            }
        ],
    )
    detail = EntryDetailService(fake).get_detail("er:fixture:1")
    weapon = next(item for item in detail.sections if item.kind == "weapon")
    assert weapon.availability == "restricted_by_profile"
    assert weapon.data is None
    wire = json.dumps(detail.model_dump(mode="json"), ensure_ascii=False).casefold()
    assert "private" not in wire
    assert "path" not in wire
    assert "record_id" not in wire


def test_weapon_skill_detail_separates_one_active_slot_from_candidates() -> None:
    fake = _response("weapon", entity_id="er:weapon:1000000")
    source_refs = [{"source_id": "local-regulation", "revision": "fixture"}]
    fake.repository.skills_for_weapon = lambda entity_id: (
        {
            "skill_entity_id": "er:skill:800",
            "name_zh": "碎步",
            "subcategory": "shared",
            "binding_kind": "built_in",
            "is_primary": True,
            "slot_role": "default_active",
            "is_default": True,
            "is_replaceable": True,
            "compatibility_category": "dagger",
            "resolution_status": "resolved",
            "source_refs": source_refs,
        },
        {
            "skill_entity_id": "er:skill:100",
            "name_zh": "狮子斩",
            "subcategory": "shared",
            "binding_kind": "ash_compatible",
            "is_primary": False,
            "slot_role": "compatible_candidate",
            "is_default": False,
            "is_replaceable": True,
            "compatibility_category": "dagger",
            "resolution_status": "resolved",
            "source_refs": source_refs,
        },
    )
    fake.repository.skill_references = lambda *args, **kwargs: ()
    detail = EntryDetailService(fake).get_detail("er:weapon:1000000")
    section = next(item for item in detail.sections if item.kind == "skill")
    assert section.data is not None
    assert [item.entity_id for item in section.data.records] == ["er:skill:800"]
    slot = section.data.active_slot
    assert slot is not None
    assert slot.capacity == 1
    assert slot.active_skill == slot.default_skill
    assert slot.active_skill is not None
    assert slot.active_skill.entity_id == "er:skill:800"
    assert [item.entity_id for item in slot.compatible_candidates] == ["er:skill:100"]
    assert slot.compatible_candidates[0].is_primary is False


def test_unresolved_weapon_skill_category_does_not_invent_candidates() -> None:
    fake = _response("weapon", entity_id="er:weapon:unknown-category")
    fake.repository.skills_for_weapon = lambda entity_id: (
        {
            "skill_entity_id": "er:skill:9999",
            "name_zh": "待确认战技",
            "subcategory": "unresolved",
            "binding_kind": "unresolved",
            "is_primary": True,
            "slot_role": "default_active",
            "is_default": True,
            "is_replaceable": False,
            "compatibility_category": None,
            "resolution_status": "unresolved",
            "source_refs": [{"source_id": "local-regulation", "revision": "fixture"}],
        },
    )
    fake.repository.skill_references = lambda *args, **kwargs: ()

    detail = EntryDetailService(fake).get_detail("er:weapon:unknown-category")
    section = next(item for item in detail.sections if item.kind == "skill")
    assert section.data is not None
    assert section.data.active_slot is not None
    assert section.data.active_slot.state == "unresolved"
    assert section.data.active_slot.compatible_candidates == ()


def test_unknown_entity_raises_a_specific_composition_error() -> None:
    fake = _response("weapon")
    fake.get_entity = lambda requested_id: SimpleNamespace(
        build_id="fixture-build",
        status="unknown_entity",
        entity=None,
    )
    with pytest.raises(EntryDetailNotFound):
        EntryDetailService(fake).get_detail("er:missing:1")


def test_drop_relations_are_bidirectional_and_empty_sections_are_omitted() -> None:
    source_refs = [
        {
            "source_id": "local-regulation",
            "revision": "fixture",
            "game_version": "1.17.1",
        }
    ]
    creature = _response(
        "creature", entity_id="er:npc:10", subcategory="creature"
    )
    creature.repository.drops_for_creature = lambda entity_id: (
        {
            "item_entity_id": "er:weapon:20",
            "entity_type": "weapon",
            "name_zh": "测试武器",
            "name_en": "Test Weapon",
            "source_refs": source_refs,
        },
    )
    creature.repository.creatures_for_drop = lambda entity_id: ()
    detail = EntryDetailService(creature).get_detail("er:npc:10")
    section = next(item for item in detail.sections if item.kind == "drops")
    assert section.data is not None
    assert section.data.direction == "creature_to_items"
    assert section.data.entities[0].entity_id == "er:weapon:20"

    empty_item = _response("weapon", entity_id="er:weapon:30")
    empty_item.repository.creatures_for_drop = lambda entity_id: ()
    assert "drops" not in {
        item.kind
        for item in EntryDetailService(empty_item).get_detail("er:weapon:30").sections
    }


def test_unknown_subcategory_uses_the_generic_section() -> None:
    detail = EntryDetailService(
        _response("weapon", subcategory="mystery")
    ).get_detail("er:fixture:1")

    assert detail.entry.detail_kind == "unknown"
    assert [section.kind for section in detail.sections] == [
        "overview",
        "generic",
        "evidence",
    ]


def test_facade_exposes_typed_detail_and_maps_unknown_entries() -> None:
    from pathlib import Path

    from elden_rag.storage import ReadOnlyRepository

    root = Path(__file__).resolve().parents[3]
    repository = ReadOnlyRepository.open_current(root / "artifacts" / "rag")
    try:
        facade = KnowledgeFacade(SearchService(repository))
        detail = facade.get_entry_detail("er:weapon:9060000")
        assert detail.entry.name_en == "Moonveil"
        assert detail.sections[0].kind == "overview"

        with pytest.raises(KnowledgeFacadeError) as caught:
            facade.get_entry_detail("er:missing:1")
        assert caught.value.code is FacadeErrorCode.NOT_FOUND
    finally:
        repository.close()

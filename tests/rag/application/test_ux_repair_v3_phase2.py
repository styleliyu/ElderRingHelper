"""Focused regression tests for Catalog UX Repair V3 Phase 2 (backend)."""
from __future__ import annotations

from typing import Any

from elden_rag.application.acquisition_presentation import (
    collapse_grace_distances,
    format_region_and_location,
)
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.interfaces.seo_pages import (
    _render_acquisition_section,
    _render_skill_section,
)


class _StubPhase2Repository:
    public_only = False

    def __init__(
        self,
        *,
        entities: dict[str, dict[str, Any]],
        skills_map: dict[str, list[dict[str, Any]]] | None = None,
        chunks_map: dict[str, tuple[dict[str, Any], ...]] | None = None,
        enrichments_map: dict[str, list[dict[str, Any]]] | None = None,
    ) -> None:
        self._entities = entities
        self._skills_map = skills_map or {}
        self._chunks_map = chunks_map or {}
        self._enrichments_map = enrichments_map or {}

    def get_entity(self, entity_id: str) -> dict[str, Any] | None:
        return self._entities.get(entity_id)

    def get_entities_many(self, entity_ids: Any) -> dict[str, dict[str, Any]]:
        return {eid: self._entities[eid] for eid in entity_ids if eid in self._entities}

    def find_entities_by_name_substring(
        self,
        substring: str,
        *,
        entity_types: tuple[str, ...] = (),
        limit: int = 20,
    ) -> tuple[dict[str, Any], ...]:
        matched = [
            ent
            for ent in self._entities.values()
            if substring in (ent.get("name_zh") or "")
            and (not entity_types or ent.get("entity_type") in entity_types)
        ]
        return tuple(matched[:limit])

    def skills_for_weapon(self, entity_id: str) -> tuple[dict[str, Any], ...]:
        return tuple(self._skills_map.get(entity_id, ()))

    def chunks_for_entities(
        self,
        entity_ids: Any,
        *,
        limit: int = 100,
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        return {eid: self._chunks_map.get(eid, ())[:limit] for eid in entity_ids}

    def enrichments_for_entity(self, entity_id: str) -> tuple[dict[str, Any], ...]:
        return tuple(self._enrichments_map.get(entity_id, ()))


class _StubSearchService:
    build_id = "p5-test-v3p2"
    profile = "local-full"
    serving_dataset_id = "eldenring"
    api_prefix = ""
    quest_enabled = False

    def __init__(self, repo: _StubPhase2Repository, responses: dict[str, dict[str, Any]]) -> None:
        self.repository = repo
        self._responses = responses

    def get_entity(self, entity_id: str) -> dict[str, Any]:
        return self._responses.get(entity_id, {"status": "not_found"})


def test_skill_section_populates_english_description_from_chunks() -> None:
    weapon = {
        "entity_id": "er:weapon:9000000",
        "entity_type": "weapon",
        "subcategory": "katana",
        "name_zh": "打刀",
        "name_en": "Uchigatana",
        "description": "东方刀剑。",
        "is_dlc": False,
    }
    skill_row = {
        "skill_entity_id": "er:skill:114",
        "entity_id": "er:skill:114",
        "name_zh": "居合",
        "name_en": "Unsheathe",
        "description": "战技：居合\n芦苇之地的剑客继承而来的战技。",
        "subcategory": "shared",
        "slot_role": "default_active",
        "is_primary": True,
        "is_default": True,
        "is_replaceable": True,
        "resolution_status": "resolved",
    }
    repo = _StubPhase2Repository(
        entities={"er:weapon:9000000": weapon},
        skills_map={"er:weapon:9000000": [skill_row]},
        chunks_map={
            "er:skill:114": (
                {
                    "chunk_id": "chunk:zh",
                    "language": "zh",
                    "text": "居合\n\n战技：居合\n\n芦苇之地的剑客继承而来的战技。",
                },
                {
                    "chunk_id": "chunk:en",
                    "language": "en",
                    "text": "Unsheathe\n\nSkill: Unsheathe\n\nSkill of swordsmen from the Land of Reeds.",
                },
            )
        },
    )
    svc = _StubSearchService(
        repo,
        {
            "er:weapon:9000000": {
                "status": "found",
                "build_id": "p5-test-v3p2",
                "entity": weapon,
                "stats": [],
                "facts": [],
                "acquisitions": [],
                "relations": [],
                "evidence": [],
            }
        },
    )
    detail = EntryDetailService(svc).get_detail("er:weapon:9000000")
    skill_sec = next(sec for sec in detail.sections if sec.kind == "skill")
    assert skill_sec.data is not None
    assert skill_sec.data.active_slot is not None
    active = skill_sec.data.active_slot.active_skill
    assert active is not None
    assert active.description_en == "Skill: Unsheathe\n\nSkill of swordsmen from the Land of Reeds."


def test_biography_curates_core_boss_lore_over_minion_armor_blurbs() -> None:
    boss = {
        "entity_id": "er:npc:905130000",
        "entity_type": "boss",
        "subcategory": "boss",
        "name_zh": "“穿刺者”梅瑟莫",
        "name_en": "Messmer the Impaler",
        "is_dlc": True,
    }
    remembrance = {
        "entity_id": "er:goods:2981",
        "entity_type": "item",
        "name_zh": "穿刺者的追忆",
        "description": "受黄金树雕琢的“穿刺者”梅瑟莫的追忆。\n梅瑟莫痛恨体内的火焰与蛇，却始终谨守母亲的命令。",
    }
    helm = {
        "entity_id": "er:protector:5001000",
        "entity_type": "armor",
        "name_zh": "梅瑟莫头盔",
        "description": "黑色蛇纹头盔\n\n“穿刺者”梅瑟莫的黑色头盔。\n在恶之蛇封印眼底，深感苦恼的时刻，唯有母亲留下的祝福抚慰他。",
    }
    minion_gauntlets = {
        "entity_id": "er:protector:5012000",
        "entity_type": "armor",
        "name_zh": "士兵臂甲",
        "description": "梅瑟莫军的士兵穿戴的臂甲。\n臂甲内外都有漆黑烟灰沾附、粘着。",
    }
    repo = _StubPhase2Repository(
        entities={
            boss["entity_id"]: boss,
            remembrance["entity_id"]: remembrance,
            helm["entity_id"]: helm,
            minion_gauntlets["entity_id"]: minion_gauntlets,
        },
        enrichments_map={
            boss["entity_id"]: [
                {
                    "kind": "biography",
                    "availability": "partial",
                    "context": {},
                    "source_refs": [{"source_id": "original_game_character_text", "kind": "fact"}],
                    "data": {
                        "paragraphs": [],
                        "excerpts": [
                            {
                                "document_id": "doc:1",
                                "title": "士兵臂甲",
                                "text": "梅瑟莫军的士兵穿戴的臂甲。\n臂甲内外都有漆黑烟灰沾附、粘着。",
                            },
                            {
                                "document_id": "doc:2",
                                "title": "士兵腿甲",
                                "text": "梅瑟莫军的士兵穿戴的腿甲。\n腿甲内外都有漆黑烟灰沾附、粘着。",
                            },
                        ],
                        "attribution": "测试出处",
                    },
                }
            ]
        },
    )
    svc = _StubSearchService(
        repo,
        {
            boss["entity_id"]: {
                "status": "found",
                "build_id": "p5-test-v3p2",
                "entity": boss,
                "stats": [],
                "facts": [],
                "acquisitions": [],
                "relations": [],
                "evidence": [],
            }
        },
    )
    detail = EntryDetailService(svc).get_detail(boss["entity_id"])
    bio = next(sec for sec in detail.sections if sec.kind == "biography")
    assert bio.data is not None
    titles = [ex.title for ex in bio.data.excerpts]
    assert titles == ["穿刺者的追忆", "梅瑟莫头盔"]
    assert "士兵臂甲" not in titles
    assert "士兵腿甲" not in titles


def test_region_location_dedup_and_grace_distance_collapse() -> None:
    assert (
        format_region_and_location("Limgrave", "Limgrave :: Crafting Kit - from Merchant Kalé")
        == "Limgrave · Crafting Kit - from Merchant Kalé"
    )
    assert format_region_and_location("Stormveil", "Stormveil") == "Stormveil"

    raw_grace = (
        "距赐福“亚基尔湖南方”约 110 米（直线位置参考）；"
        "距赐福“亚基尔湖南方”约 148 米（直线位置参考）；"
        "距赐福“关卡前方”约 60 米（直线位置参考）"
    )
    collapsed = collapse_grace_distances(raw_grace)
    assert "赐福「关卡前方」附近（约 60 米）" in collapsed
    assert "赐福「亚基尔湖南方」附近（2 处，约 110–148 米）" in collapsed

    # Verify SSR renderers use both deduplicated region/location and English skill descriptions.
    acq_html = _render_acquisition_section(
        {
            "records": [
                {
                    "acquisition_type": "merchant",
                    "region": "Limgrave",
                    "location": "Limgrave :: Crafting Kit - from Merchant Kalé",
                }
            ]
        },
        lang="en",
    )
    assert "Limgrave · Crafting Kit - from Merchant Kalé" in acq_html
    assert "Limgrave · Limgrave ::" not in acq_html

    skill_html = _render_skill_section(
        {
            "records": [
                {
                    "entity_id": "er:skill:114",
                    "name_zh": "居合",
                    "name_en": "Unsheathe",
                    "description": "战技：居合",
                    "description_en": "Skill: Unsheathe",
                }
            ]
        },
        dataset_id="eldenring",
        lang="en",
    )
    assert "Skill: Unsheathe" in skill_html
    assert "战技：居合" not in skill_html

"""Phase 1 regression tests for Catalog UX Repair V3 (1.1 ~ 1.5)."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from elden_rag.application.diff_presentation import project_public_dataset_diff_dict
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.location_disambiguation import (
    build_location_disambiguation,
    clean_location_name,
)
from elden_rag.domain.entry_detail import EntryDetailRequest
from elden_rag.interfaces.seo_pages import _render_entry_html
from elden_rag.retrieval.conditions import parse_conditions


def _stub_service(
    *,
    entities: dict[str, dict[str, Any]],
    enrichments: dict[str, list[dict[str, Any]]] | None = None,
    detail_records: dict[str, list[dict[str, Any]]] | None = None,
    stats: dict[str, list[dict[str, Any]]] | None = None,
    skills: dict[str, list[dict[str, Any]]] | None = None,
    dataset_id: str = "eldenring",
) -> EntryDetailService:
    enr_map = enrichments or {}
    rec_map = detail_records or {}
    stat_map = stats or {}
    skill_map = skills or {}

    class _StubRepo:
        build_id = "p5-ux-repair-v3"
        public_only = False

        def get_entity(self, eid: str) -> dict[str, Any] | None:
            return entities.get(eid)

        def get_entities_many(self, eids: Any) -> dict[str, dict[str, Any]]:
            return {eid: entities[eid] for eid in eids if eid in entities}

        def identity_member_ids(self, eid: str) -> tuple[str, ...]:
            ent = entities.get(eid)
            if not ent or not ent.get("identity_id"):
                return (eid,) if ent else ()
            iid = ent["identity_id"]
            return tuple(k for k, v in entities.items() if v.get("identity_id") == iid)

        def aliases_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def facts_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def stats_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return list(stat_map.get(eid, ()))

        def acquisitions_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def relations_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def enrichments_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return list(enr_map.get(eid, ()))

        def detail_records_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return list(rec_map.get(eid, ()))

        def detail_records_for_entities(self, eids: Any) -> dict[str, list[dict[str, Any]]]:
            return {eid: list(rec_map.get(eid, ())) for eid in eids}

        def drops_for_creature(self, eid: str) -> list[dict[str, Any]]:
            return []

        def creatures_for_drop(self, eid: str) -> list[dict[str, Any]]:
            return []

        def skills_for_weapon(self, eid: str) -> list[dict[str, Any]]:
            return list(skill_map.get(eid, ()))

    repo = _StubRepo()
    svc = SimpleNamespace(
        repository=repo,
        profile=SimpleNamespace(value="local-full"),
        serving_dataset_id=dataset_id,
        api_prefix="" if dataset_id == "eldenring" else f"/datasets/{dataset_id}",
        quest_enabled=False,
        quest_service=None,
        get_entity=lambda eid: SimpleNamespace(
            model_dump=lambda mode="python": {
                "build_id": repo.build_id,
                "status": "found" if eid in entities else "unknown_entity",
                "entity": entities.get(eid),
                "aliases": [],
                "facts": [],
                "stats": list(stat_map.get(eid, ())),
                "acquisitions": [],
                "evidence": [],
                "relations": [],
                "related_entities": [],
            }
        ),
    )
    return EntryDetailService(svc)


def test_vanilla_detail_and_ssr_never_emit_mod_dataset_diff() -> None:
    """1.1: Vanilla dataset must strip legacy dataset_diff rows in API and SSR."""
    uchigatana = {
        "entity_id": "er:weapon:9000000",
        "entity_type": "weapon",
        "subcategory": "katana",
        "name_zh": "打刀",
        "name_en": "Uchigatana",
        "is_dlc": False,
        "description": "芦苇之地武士持有的刀。",
    }
    legacy_diff = {
        "kind": "dataset_diff",
        "availability": "available",
        "context": {"game_version": "1.17.1", "context": "shared"},
        "source_refs": [{"source_id": "legacy:diff", "kind": "fact"}],
        "data": {
            "dataset_id": "eldenring",
            "paired_dataset_id": "convergence",
            "paired_entity_id": "er:weapon:9000000",
            "paired_name_zh": "打刀",
            "paired_name_en": "Uchigatana",
            "status": "modified",
            "diff_items": [
                {
                    "field": "EquipParamWeapon.correctAgility",
                    "label": "灵巧补正系数",
                    "vanilla_value": 50,
                    "mod_value": 85,
                    "delta": "+35",
                    "unit": None,
                    "category": "other",
                }
            ],
        },
    }

    vanilla_detail = _stub_service(
        entities={"er:weapon:9000000": uchigatana},
        enrichments={"er:weapon:9000000": [legacy_diff]},
        dataset_id="eldenring",
    ).get_detail(EntryDetailRequest(entity_id="er:weapon:9000000"))

    assert not any(sec.kind == "dataset_diff" for sec in vanilla_detail.sections)
    html_zh = _render_entry_html(
        detail_dict=vanilla_detail.model_dump(mode="json"),
        dataset_id="eldenring",
        base_url="http://localhost",
        lang="zh",
    )
    assert "差异对照" not in html_zh
    assert "查看法魂版本" not in html_zh


def test_diff_scaling_normalization_is_decimal_and_idempotent_and_drops_placeholders() -> None:
    """1.1: Scaling percent->decimal is strictly idempotent and placeholder description rows vanish."""
    raw = {
        "dataset_id": "convergence",
        "paired_dataset_id": "eldenring",
        "paired_entity_id": "er:weapon:9000000",
        "paired_name_zh": "打刀",
        "paired_name_en": "Uchigatana",
        "status": "modified",
        "diff_items": [
            {
                "field": "EquipParamWeapon.correctAgility",
                "label": "灵巧补正系数",
                "vanilla_value": 50,
                "mod_value": 85,
                "delta": "+35",
                "unit": None,
                "category": "other",
            },
            {
                "field": "text.description",
                "label": "物品说明",
                "vanilla_value": "有说明",
                "mod_value": "有说明（已改动）",
                "delta": "变更",
                "unit": None,
                "category": "text",
            },
        ],
    }

    first = project_public_dataset_diff_dict(raw)
    assert len(first["diff_items"]) == 1
    item = first["diff_items"][0]
    assert item["field"] == "scaling.dexterity"
    assert item["vanilla_value"] == 0.5
    assert item["mod_value"] == 0.85
    assert item["delta"] == "+0.35"

    # Re-projecting the already normalized output must NOT divide by 100 again.
    second = project_public_dataset_diff_dict(first)
    assert len(second["diff_items"]) == 1
    item2 = second["diff_items"][0]
    assert item2["field"] == "scaling.dexterity"
    assert item2["vanilla_value"] == 0.5
    assert item2["mod_value"] == 0.85
    assert item2["delta"] == "+0.35"


def test_location_clean_and_evidence_based_disambiguation() -> None:
    """1.2: Strip serial counters and duplicate EN parens, keep real parens, disambiguate by evidence."""
    assert clean_location_name("小黄金树（交界地·第3处）", "Minor Erdtree") == "小黄金树"
    assert clean_location_name("废弃教堂（Church Ruins）", "Church Ruins") == "废弃教堂"
    assert clean_location_name("安瑟尔河（井底）", "Ainsel River Well Depths") == "安瑟尔河（井底）"

    entities = [
        {"entity_id": "er:place:61000", "entity_type": "location", "name_zh": "宁姆格福", "name_en": "Limgrave"},
        {"entity_id": "er:place:62000", "entity_type": "location", "name_zh": "湖之利耶尼亚", "name_en": "Liurnia of the Lakes"},
        {"entity_id": "er:place:6100100", "entity_type": "location", "name_zh": "小黄金树（交界地·第1处）", "name_en": "Minor Erdtree"},
        {"entity_id": "er:place:6200100", "entity_type": "location", "name_zh": "小黄金树（交界地·第2处）", "name_en": "Minor Erdtree"},
        {"entity_id": "er:place:6200200", "entity_type": "location", "name_zh": "小黄金树（交界地·第3处）", "name_en": "Minor Erdtree"},
        {"entity_id": "er:place:620090", "entity_type": "location", "name_zh": "改宗边境塔", "name_en": "Converted Fringe Tower"},
    ]
    geo_by_id = {
        "er:place:6100100": {
            "links": [{"relation": "region", "entity_id": "er:place:61000", "name": "宁姆格福"}],
            "positions": [{"map_id": "m60_44_36_00", "x": 100.0, "z": 100.0}],
        },
        "er:place:6200100": {
            "links": [{"relation": "region", "entity_id": "er:place:62000", "name": "湖之利耶尼亚"}],
            "positions": [{"map_id": "m60_35_44_00", "x": 10.0, "z": 10.0}],
        },
        "er:place:6200200": {
            "links": [{"relation": "region", "entity_id": "er:place:62000", "name": "湖之利耶尼亚"}],
            "positions": [{"map_id": "m60_38_49_00", "x": 20.0, "z": 20.0}],
        },
        "er:place:620090": {
            "coverage_note": "传送地点。传送分组：湖之利耶尼亚。",
            "positions": [{"map_id": "m60_38_49_00", "x": 25.0, "z": 25.0}],
        },
    }

    clean_names, hints = build_location_disambiguation(entities, geo_by_id)
    assert clean_names["er:place:6100100"] == "小黄金树"
    h1 = hints["er:place:6100100"]["zh"]
    h2 = hints["er:place:6200100"]["zh"]
    h3 = hints["er:place:6200200"]["zh"]
    assert h1 == "宁姆格福"
    assert "湖之利耶尼亚" in h2 and "湖之利耶尼亚" in h3
    assert h2 != h3
    for h in (h1, h2, h3):
        assert "第" not in h and "处" not in h


def test_weapon_variant_resolves_to_canonical_with_localized_affinities_and_infusion_skill_flag() -> None:
    """1.3: Variant URL resolves onto canonical weapon, THT raw affinity keys localize, Convergence skill replaceability uses infusion_enabled."""
    primary = {
        "entity_id": "er:weapon:9000000",
        "entity_type": "weapon",
        "subcategory": "katana",
        "identity_id": "er:identity:entry:convergence:weapon:9000000",
        "identity_primary": True,
        "form_id": "standard",
        "name_zh": "打刀",
        "name_en": "Uchigatana",
        "is_dlc": False,
        "description": "主武器说明。",
    }
    fire_variant = {
        "entity_id": "er:weapon:9000400",
        "entity_type": "weapon",
        "subcategory": "katana",
        "identity_id": "er:identity:entry:convergence:weapon:9000000",
        "identity_primary": False,
        "form_id": "affinity:fire",
        "name_zh": "火焰打刀",
        "name_en": "Fire Uchigatana",
        "is_dlc": False,
        "description": "",
    }
    unsheathe = {
        "entity_id": "er:skill:200",
        "entity_type": "skill",
        "name_zh": "居合",
        "name_en": "Unsheathe",
    }
    records = {
        "er:weapon:9000000": [
            {
                "game_version": "conv-2.2",
                "context": "shared",
                "base": {"flags": {"is_custom": True}},
                "computed": {
                    "inputs": {"infusion_enabled": True},
                    "equipment": {
                        "schema_version": "p10-equipment-v1",
                        "rows": [
                            {
                                "upgrade_level": 0,
                                "affinity": "standard",
                                "attack_power": {"physical": 115},
                                "weight": 5.5,
                            },
                            {
                                "upgrade_level": 0,
                                "affinity": "fire",
                                "attack_power": {"physical": 95, "fire": 95},
                                "weight": 5.5,
                            },
                        ],
                    },
                },
                "source_refs": [{"source_id": "param:weapon"}],
            }
        ],
    }
    skills = {
        "er:weapon:9000000": [
            {
                "skill_entity_id": "er:skill:200",
                "name_zh": "居合",
                "name_en": "Unsheathe",
                "slot_role": "default_active",
                "is_default": True,
                "is_replaceable": False,
                "compatibility_category": "current_parameter_configuration",
                "resolution_status": "resolved",
                "source_refs": [{"source_id": "param:skill"}],
            }
        ]
    }

    service = _stub_service(
        entities={
            "er:weapon:9000000": primary,
            "er:weapon:9000400": fire_variant,
            "er:skill:200": unsheathe,
        },
        detail_records=records,
        skills=skills,
        dataset_id="convergence",
    )

    detail = service.get_detail(EntryDetailRequest(entity_id="er:weapon:9000400"))
    # Smoothly resolves onto canonical weapon with fire affinity selected
    assert detail.entry.entity_id == "er:weapon:9000000"
    assert detail.entry.description == "主武器说明。"
    weapon_sec = next(s for s in detail.sections if s.kind == "weapon")
    assert weapon_sec.data is not None
    assert weapon_sec.data.available_affinities == ("standard", "fire")
    assert weapon_sec.data.stats[0].affinity == "fire"
    assert weapon_sec.data.stats[0].attack_power == {"physical": 95, "fire": 95}

    # THT/Mod affinity labels must be localized Chinese, never raw "fire"
    assert detail.weapon_affinities is not None
    labels = [v.label for v in detail.weapon_affinities.variants]
    assert labels == ["普通", "火焰"]
    assert "fire" not in labels

    # Convergence skill replaceability honors computed.inputs.infusion_enabled
    skill_sec = next(s for s in detail.sections if s.kind == "skill")
    assert skill_sec.data is not None
    assert skill_sec.data.active_slot is not None
    assert skill_sec.data.active_slot.is_replaceable is True


def test_weapon_type_33_unarmed_condition_recognized() -> None:
    """1.5: Weapon type 33 (徒手) is recognized in retrieval conditions."""
    parsed = parse_conditions("徒手")
    assert parsed.weapon_types == (33,)
    assert parsed.entity_types == ("weapon",)

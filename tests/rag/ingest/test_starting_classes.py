"""Tests for Vanilla (12) and Convergence (27) starting class builders and 2-note parser."""
from __future__ import annotations

from pathlib import Path
import sqlite3

from elden_rag.domain.entry_detail import StartingClassSection
from elden_rag.ingest.convergence import read_param, read_text_directory
from elden_rag.ingest.starting_classes import (
    CONVERGENCE_CLASS_IDS,
    VANILLA_CLASS_IDS,
    _GuideEntityResolver,
    build_convergence_starting_classes,
    build_vanilla_starting_classes,
    parse_convergence_class_notes,
)


def test_parse_convergence_class_notes_preserves_order_and_distinguishes_caster_vs_martial():
    entities = [
        {"entity_id": "er:goods:1001", "entity_type": "item", "name_zh": "闪光辉石卢恩", "name_en": "Glimmering Glintstone Rune"},
        {"entity_id": "er:goods:1002", "entity_type": "item", "name_zh": "明亮辉石卢恩", "name_en": "Radiant Glintstone Rune"},
        {"entity_id": "er:place:10", "entity_type": "location", "name_zh": "湖傍结晶洞窟", "name_en": "Lakeside Crystal Cave"},
        {"entity_id": "er:place:11", "entity_type": "location", "name_zh": "史东薇尔城", "name_en": "Stormveil Castle"},
        {"entity_id": "er:protector:1", "entity_type": "armor", "name_zh": "葛瑞克骑士臂甲", "name_en": "Godrick Knight Gauntlets"},
        {"entity_id": "er:protector:2", "entity_type": "armor", "name_zh": "葛瑞克骑士腿甲", "name_en": "Godrick Knight Greaves"},
        {"entity_id": "er:weapon:1", "entity_type": "weapon", "name_zh": "名刀月隐", "name_en": "Moonveil"},
        {"entity_id": "er:weapon:2", "entity_type": "weapon", "name_zh": "重复武器", "name_en": "Blade A"},
        {"entity_id": "er:weapon:3", "entity_type": "weapon", "name_zh": "重复武器", "name_en": "Blade B"},
    ]
    resolver = _GuideEntityResolver(entities)

    # Caster note 1 + note 2
    note1_zh = (
        "辉石魔法师主要使用智力，造成魔力属性伤害。\n"
        "以下地点可获得辉石法术卢恩：\n"
        "闪光辉石卢恩 - 湖傍结晶洞窟\n"
        "明亮辉石卢恩 - 改宗边境塔\n\n"
        "辉石魔法师值得注意的防具套装：\n"
        "魔法剑士套装 - 于罗杰尔处获取\n"
        "满月女王套装 - 击败蕾娜菈后可在解指处购买"
    )
    note2_zh = (
        "辉石魔法师主要使用智力。\n"
        "辉石魔法师值得注意的武器：\n"
        "名刀月隐 - 湖傍结晶洞窟\n"
        "重复武器 - 史东薇尔城宝箱"
    )
    note2_en = (
        "Glint Sorcerers primarily use Intelligence.\n"
        "Weapons of note:\n"
        "Moonveil - Lakeside Crystal Cave\n"
        "Blade B - Stormveil Castle Chest"
    )
    caster = parse_convergence_class_notes(note1_zh, None, note2_zh, note2_en, resolver)
    assert [r.name for r in caster["spell_runes"]] == ["闪光辉石卢恩", "明亮辉石卢恩"]
    assert caster["spell_runes"][0].entity_id == "er:goods:1001"
    assert caster["spell_runes"][0].location_entity_id == "er:place:10"
    assert len(caster["armor_sets"]) == 2
    assert caster["armor_sets"][0].items[0].name == "魔法剑士套装"
    assert [w.entity_id for w in caster["recommended_weapons"]] == ["er:weapon:1", "er:weapon:3"]
    assert caster["recommended_weapons"][1].location_entity_id == "er:place:11"

    # Martial note 1 (piece-by-piece grouped by blank lines, no spell runes)
    martial_note1 = (
        "葛瑞克骑士臂甲 - 湖傍结晶洞窟\n"
        "葛瑞克骑士腿甲 - 史东薇尔城宝箱\n\n"
        "蕾妲铠甲 - 恩惠教堂"
    )
    martial = parse_convergence_class_notes(martial_note1, None, None, None, resolver)
    assert martial["spell_runes"] == ()
    assert len(martial["armor_sets"]) == 2
    assert martial["armor_sets"][0].title == "葛瑞克骑士套装"
    assert [i.entity_id for i in martial["armor_sets"][0].items] == ["er:protector:1", "er:protector:2"]
    assert martial["armor_sets"][1].title == "蕾妲铠甲"
    assert martial["recommended_weapons"] == ()


def test_parse_convergence_class_notes_expands_armor_sets_multiform_and_compound_weapons():
    entities = [
        {"entity_id": "er:protector:510000", "entity_type": "armor", "name_zh": "女王弯月冠", "name_en": "Queen's Crescent Crown"},
        {"entity_id": "er:protector:510100", "entity_type": "armor", "name_zh": "女王长袍", "name_en": "Queen's Robe"},
        {"entity_id": "er:protector:511000", "entity_type": "armor", "name_zh": "女王弯月冠（轻装）", "name_en": "Queen's Crescent Crown (Altered)"},
        {"entity_id": "er:protector:50300", "entity_type": "armor", "name_zh": "凯丹长裤", "name_en": "Kaiden Trousers"},
        {"entity_id": "er:weapon:3250000", "entity_type": "weapon", "name_zh": "王室分刃", "name_en": "Regal Splitblade"},
        {"entity_id": "er:weapon:3255000", "entity_type": "weapon", "name_zh": "王室分刃", "name_en": "Regal Splitblade"},
        {"entity_id": "er:weapon:3190000", "entity_type": "weapon", "name_zh": "石像鬼大剑", "name_en": "Gargoyle's Greatsword"},
        {"entity_id": "er:weapon:18150000", "entity_type": "weapon", "name_zh": "石像鬼戟", "name_en": "Gargoyle's Halberd"},
        {"entity_id": "er:weapon:14120000", "entity_type": "weapon", "name_zh": "罗泽司的斧", "name_en": "Rosus' Axe"},
    ]
    resolver = _GuideEntityResolver(entities)
    note1_zh = (
        "值得注意的防具套装：\n"
        "满月女王套装 - 击败蕾娜菈后可在解指处购买\n\n"
        "凯丹腿甲 - 日荫城"
    )
    note2_zh = (
        "值得注意的武器：\n"
        "王室分刃 - 史东薇尔城\n"
        "石像鬼大剑/戟 - 永恒之城\n"
        "罗泽斯的斧 - 黑刀地下墓地"
    )
    parsed = parse_convergence_class_notes(note1_zh, None, note2_zh, None, resolver)
    # Whole armor set expands to base pieces (skipping Altered)
    queen_item = parsed["armor_sets"][0].items[0]
    assert queen_item.entity_id is None
    assert [ref.entity_id for ref in queen_item.linked_entities] == ["er:protector:510000", "er:protector:510100"]
    # Typo single piece binds cleanly
    kaiden_item = parsed["armor_sets"][1].items[0]
    assert kaiden_item.entity_id == "er:protector:50300"
    # Multi-form, compound, and typo weapons all bind
    w0, w1, w2 = parsed["recommended_weapons"]
    assert [ref.entity_id for ref in w0.linked_entities] == ["er:weapon:3250000", "er:weapon:3255000"]
    assert [ref.entity_id for ref in w1.linked_entities] == ["er:weapon:3190000", "er:weapon:18150000"]
    assert w2.entity_id == "er:weapon:14120000"
    assert parsed["bound_items"] == parsed["total_items"] == 5


def test_real_local_vanilla_12_classes_if_present():
    v_reg = Path("data/sources/eldenring-local-params/regulation-bin")
    v_game = Path("data/sources/eldenring-local-game/zhocn")
    v_db = Path("artifacts/rag/v0.2.3-acceptance/eldenring-candidate/detail/p5-d72d3eef0091a7a5/knowledge.sqlite3")
    if not (v_reg.is_dir() and v_game.is_dir() and v_db.is_file()):
        return
    with sqlite3.connect(v_db) as con:
        existing = [
            {"entity_id": r[0], "entity_type": r[1], "name_zh": r[2], "name_en": r[3]}
            for r in con.execute("SELECT entity_id, entity_type, name_zh, name_en FROM entities")
        ]
    entities, docs, enrichments = build_vanilla_starting_classes(v_reg, v_game, existing)
    assert len(entities) == len(VANILLA_CLASS_IDS) == 12
    assert len(docs) == 12
    assert len(enrichments) == 12
    by_id = {e.entity_id: e for e in entities}
    assert by_id["er:class:3006"].name_zh == "密使"
    assert "密使" in (by_id["er:class:3006"].description or "")
    assert by_id["er:class:3007"].name_zh == "武士"
    assert "武士" in (by_id["er:class:3007"].description or "")
    assert by_id["er:class:3010"].name_zh == "伊德斯骑士"
    assert by_id["er:class:3011"].name_zh == "重装骑士"
    sec_3010 = StartingClassSection.model_validate(
        next(row["section"] for row in enrichments if row["entity_id"] == "er:class:3010")
    )
    assert sec_3010.data is not None
    assert sec_3010.data.level == 7
    assert any(item.entity_id == "er:weapon:67530000" for item in sec_3010.data.starting_equipment)


def test_real_local_convergence_27_classes_if_present():
    c_raw = Path("artifacts/rag/convergence-20261025")
    c_db = Path("artifacts/rag/v0.2.3-acceptance/convergence-candidate/detail/p5-c92f4b2041f56447/knowledge.sqlite3")
    if not ((c_raw / "regulation-bin/CharaInitParam.param.xml").is_file() and c_db.is_file()):
        return
    from datetime import date
    from elden_rag.domain.p0 import Entity, SourceRef

    c_zh, _ = read_text_directory(c_raw / "zhocn", c_raw)
    c_en, _ = read_text_directory(c_raw / "engus", c_raw)
    c_chara = read_param(c_raw / "regulation-bin", "CharaInitParam")
    dummy_ref = SourceRef(
        source_id="convergence:test", kind="fact", path="local://test",
        revision="sha256:test", captured_at=date(2026, 10, 25),
        game_version="convergence-3.0.2.0", license="test", usage_restrictions="local-full",
    )
    with sqlite3.connect(c_db) as con:
        existing = [
            Entity(
                schema_version=1, entity_id=r[0], game_id=None, entity_type=r[1], subcategory=r[1],
                name_zh=r[2], name_en=r[3], aliases=(), is_dlc=None,
                identity_id=r[4], identity_primary=bool(r[5]),
                description=None, verification_status="verified_source_record_identity",
                evidence_document_ids=(), source_refs=(dummy_ref,),
            )
            for r in con.execute("SELECT entity_id, entity_type, name_zh, name_en, identity_id, identity_primary FROM entities")
        ]
    entities, docs, enrichments, report = build_convergence_starting_classes(
        c_chara, c_zh, c_en, existing,
        reference=lambda row: dummy_ref,
        map_parameter_ref=lambda t, k: dummy_ref,
        text_hash=lambda f: "0" * 64,
    )
    assert len(entities) == len(CONVERGENCE_CLASS_IDS) == 27
    assert len(docs) == 27
    assert len(enrichments) == 27
    assert report["classes"] == 27
    assert report["guide_items_bound"] > 300
    sec_map = {row["entity_id"]: StartingClassSection.model_validate(row["section"]).data for row in enrichments}
    # 3000 扈从 (martial: 0 runes, 4 armor sets, 14 weapons)
    assert sec_map["er:class:3000"].spell_runes == ()
    assert len(sec_map["er:class:3000"].armor_sets) == 4
    assert len(sec_map["er:class:3000"].recommended_weapons) == 14
    # 3007 辉石魔法师 (caster: 5 runes, 7 armor sets, 14 weapons)
    assert len(sec_map["er:class:3007"].spell_runes) == 5
    assert len(sec_map["er:class:3007"].armor_sets) == 7
    assert len(sec_map["er:class:3007"].recommended_weapons) == 14
    # 3028 囚犯 (0 runes, 3 armor sets, 0 weapons)
    assert sec_map["er:class:3028"].spell_runes == ()
    assert len(sec_map["er:class:3028"].armor_sets) == 3
    assert sec_map["er:class:3028"].recommended_weapons == ()

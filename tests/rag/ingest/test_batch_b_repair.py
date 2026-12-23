"""Batch B regression tests: identity table, er-ap cleaning, THT extraction, and Overlay v2 routes."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import xml.etree.ElementTree as ET

import pytest


def test_identity_audit_table_distinguishes_five_relations_and_variants() -> None:
    from elden_rag.ingest.identity_audit import IdentityDecision, build_identity_decisions

    vanilla = [
        {"entity_id": "er:weapon:1000000", "entity_type": "weapon", "name_zh": "短剑", "name_en": "Dagger"},
        {"entity_id": "er:goods:232000", "entity_type": "spirit_ash", "name_zh": "腐败野狗的骨灰", "name_en": "Rotten Stray Ashes"},
        {"entity_id": "er:goods:8222", "entity_type": "item", "name_zh": "旧物品", "name_en": "Old Item"},
    ]
    mod = [
        {"entity_id": "er:weapon:1000000", "entity_type": "weapon", "name_zh": "短剑", "name_en": "Dagger"},
        {"entity_id": "er:goods:232000", "entity_type": "spirit_ash", "name_zh": "梅琳娜的骨灰", "name_en": None},
        {"entity_id": "er:weapon:3120000", "entity_type": "weapon", "name_zh": "风暴王剑", "name_en": None},
    ]
    review = {
        "entities": {
            "er:weapon:1000000": {"mapping_status": "matched", "diff_status": "unchanged", "original_entity_id": "er:weapon:1000000"},
            "er:goods:232000": {"mapping_status": "new", "diff_status": "added", "original_entity_id": "er:goods:232000", "replacement_of": "er:goods:232000"},
            "er:weapon:3120000": {"mapping_status": "new", "diff_status": "added"},
        },
        "removed_tombstones": [
            {"tombstone_id": "er:tombstone:the-hollow-throne:er:goods:8222", "original_entity_id": "er:goods:8222", "reason": "removed_in_mod"}
        ],
    }
    decisions = build_identity_decisions(
        dataset="the-hollow-throne",
        release="tht-1.17.1",
        mode="standard",
        vanilla_entities=vanilla,
        mod_entities=mod,
        review=review,
        mod_variants=[("er:weapon:1000000", "heavy:+25")],
        vanilla_variants=[],
    )
    by_key = {(d.entity_id, d.variant_key): d for d in decisions}
    assert by_key[("er:weapon:1000000", "primary")].relation == "same_entity"
    assert by_key[("er:goods:232000", "primary")].relation == "replaced"
    assert by_key[("er:goods:232000", "primary")].base_id == "er:goods:232000"
    assert by_key[("er:weapon:3120000", "primary")].relation == "added"
    assert by_key[("er:tombstone:the-hollow-throne:er:goods:8222", "primary")].relation == "removed"
    # Variant missing same-granularity baseline must stay unresolved
    assert by_key[("er:weapon:1000000", "heavy:+25")].relation == "unresolved"
    assert all(isinstance(d, IdentityDecision) for d in decisions)


def test_er_ap_cleaning_fixes_dragonice_greatclaw_gargoyle_flamespear_and_warrior_jar() -> None:
    from elden_rag.ingest.er_ap_cleaning import build_cleaned_er_ap_acquisitions

    entities = [
        {"entity_id": "er:goods:920", "entity_type": "consumable", "name_zh": "解冻苔药", "name_en": "Thawfrost Boluses"},
        {"entity_id": "er:goods:7020", "entity_type": "incantation", "name_zh": "龙冰", "name_en": "Dragonice"},
        {"entity_id": "er:weapon:23060000", "entity_type": "weapon", "name_zh": "大龙爪", "name_en": "Dragon Greatclaw"},
        {"entity_id": "er:weapon:32040000", "entity_type": "shield", "name_zh": "龙爪盾", "name_en": "Dragonclaw Shield"},
        {"entity_id": "er:weapon:3190000", "entity_type": "weapon", "name_zh": "石像鬼大剑", "name_en": "Gargoyle's Greatsword"},
        {"entity_id": "er:weapon:10080000", "entity_type": "weapon", "name_zh": "石像鬼双头剑", "name_en": "Gargoyle's Twinblade"},
        {"entity_id": "er:protector:5183000", "entity_type": "armor", "name_zh": "带翼蛇头盔", "name_en": "Winged Serpent Helm"},
        {"entity_id": "er:gem:417000", "entity_type": "ash_of_war", "name_zh": "战灰：火焰枪", "name_en": "Ash of War: Flame Spear"},
        {"entity_id": "er:accessory:1230", "entity_type": "talisman", "name_zh": "战士壶碎片", "name_en": "Warrior Jar Shard"},
    ]
    locations = {
        "Mountaintops of the Giants": [
            ("Mountaintops of the Giants :: Thawfrost Boluses - from Hermit Merchant", 7770458, 190030),
        ],
        "Caelid": [
            ("Caelid :: [Incantation] Dragonice - from Cathedral of Dragon Communion", 7770507, 290510),
        ],
        "Altus": [
            ("Altus :: Dragon Greatclaw - Draconic Tree Sentinel", 7770707, 530315),
            ("Altus :: Dragonclaw Shield - Draconic Tree Sentinel", 7900145, 530315),
        ],
        "Siofra River": [
            ("Siofra River :: Gargoyle's Greatsword - around Underground Roadside", 7770657, 510100),
            ("Siofra River :: Gargoyle's Twinblade - around Underground Roadside", 7900118, 510100),
        ],
        "Shadow Keep": [
            ("Shadow Keep :: Winged Serpent Helm - around Storehouse, First Floor", 7771981, 21017991),
            ("Shadow Keep :: Ash of War: Flame Spear - around Storehouse, First Floor", 7900198, 21017991),
        ],
        "Farum Azula": [
            ("Farum Azula :: Warrior Jar Shard - near Starscourge Radahn", 7770580, 400175),
        ],
    }
    location_tags = {
        7770458: ["Shop"],
        7770507: ["Shop"],
        7770707: ["Boss"],
        7900145: ["Boss"],
        7770657: ["Boss"],
        7900118: ["Boss"],
        7771981: [],
        7900198: [],
        7770580: [],
    }
    shop_row_ids = {
        "7770458": [100903, 900003, 900013],
        "7770507": [101951],
    }
    shop_rows = {
        "100903": {"equipType": "3", "equipId": "920", "value": "1200"},
        "900003": {"equipType": "3", "equipId": "7020", "value": "4"},
        "900013": {"equipType": "3", "equipId": "7020", "value": "4"},
        "101951": {"equipType": "3", "equipId": "7020", "value": "1"},
    }
    map_lots = {
        "30315": {"getItemFlagId": "530315", "lotItemCategory01": "2", "lotItemId01": "23060000", "lotItemBasePoint01": "1000"},
        "30316": {"getItemFlagId": "530315", "lotItemCategory01": "2", "lotItemId01": "32040000", "lotItemBasePoint01": "1000"},
        "10100": {"getItemFlagId": "510100", "lotItemCategory01": "2", "lotItemId01": "3190000", "lotItemBasePoint01": "1000"},
        "10101": {"getItemFlagId": "510100", "lotItemCategory01": "2", "lotItemId01": "10080000", "lotItemBasePoint01": "1000"},
        "21011991": {"getItemFlagId": "21017991", "lotItemCategory01": "3", "lotItemId01": "5183000", "lotItemBasePoint01": "1000"},
        "21011992": {"getItemFlagId": "21017991", "lotItemCategory01": "5", "lotItemId01": "417000", "lotItemBasePoint01": "1000"},
        "111700": {"getItemFlagId": "400175", "lotItemCategory01": "4", "lotItemId01": "1230", "lotItemBasePoint01": "1000"},
    }
    records, audit_entries, summary = build_cleaned_er_ap_acquisitions(
        entities=entities,
        locations=locations,
        location_tags=location_tags,
        shop_row_ids=shop_row_ids,
        check_lots={"map": {}, "enemy": {}},
        lot_rows={"map": map_lots, "enemy": {}},
        shop_rows=shop_rows,
        source_refs=[{"source_id": "local_regulation"}, {"source_id": "er_archipelago_locations"}],
    )

    by_ent: dict[str, list[dict]] = {}
    for rec in records:
        by_ent.setdefault(rec["entity_id"], []).append(rec)

    # 1. Dragonice must NOT get Thawfrost Boluses from 7770458
    dragonice_locs = [r["location"] for r in by_ent["er:goods:7020"]]
    assert len(dragonice_locs) == 1
    assert all("Thawfrost" not in loc for loc in dragonice_locs)
    assert "Cathedral of Dragon Communion" in dragonice_locs[0]

    # 2. Dragon Greatclaw & Dragonclaw Shield each get their own row and clean location
    assert len(by_ent["er:weapon:23060000"]) == 1
    assert by_ent["er:weapon:23060000"][0]["local_param_row_id"] == "30315"
    assert len(by_ent["er:weapon:32040000"]) == 1
    assert by_ent["er:weapon:32040000"][0]["local_param_row_id"] == "30316"
    assert "Dragon Greatclaw" not in by_ent["er:weapon:32040000"][0]["location"]

    # 3. Gargoyle's Twinblade must NOT get Gargoyle's Greatsword label
    assert len(by_ent["er:weapon:10080000"]) == 1
    assert "Gargoyle's Greatsword" not in by_ent["er:weapon:10080000"][0]["location"]

    # 4. Winged Serpent Helm & Flame Spear each get their own clean row and label
    assert len(by_ent["er:protector:5183000"]) == 1
    assert "Flame Spear" not in by_ent["er:protector:5183000"][0]["location"]
    assert len(by_ent["er:gem:417000"]) == 1
    assert "Winged Serpent Helm" not in by_ent["er:gem:417000"][0]["location"]

    # 5. Warrior Jar Shard region/landmark contradiction must be flagged in audit and stripped from public location
    jar_audit = [a for a in audit_entries if a["external_location_id"] == "7770580"]
    assert jar_audit and jar_audit[0]["status"] in ("fixed", "pending_review")
    assert "Starscourge Radahn" not in (by_ent["er:accessory:1230"][0].get("location") or "")
    assert summary["suspicious_audited"] >= 4


def test_tht_adapter_extracts_shop_materials_setnum_weights_enemy_groups_and_unnamed_npcs(tmp_path: Path) -> None:
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    from test_tht_adapter import _build_param, _create_mini_decoded_tht, _write_xml
    from elden_rag.domain.dataset import Release, ReleaseSpec
    from elden_rag.ingest.knowledge import Writer, create_store
    from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_tht_standard

    def _param(fields, rows):
        return _build_param([(n, t, str(d)) for n, t, d in fields], [{"id": rid, **vals} for rid, vals in rows])

    decoded = _create_mini_decoded_tht(tmp_path)
    reg = decoded / "regulation-bin"

    # Add ShopLineupParam with mtrlId (remembrance/material + currency + infinite stock + omnipotent excluded)
    _write_xml(
        reg / "EquipMtrlSetParam.param.xml",
        _param(
            [
                ("materialId01", "s32", -1),
                ("materialCate01", "u8", 4),
                ("itemNum01", "s8", 1),
            ],
            [
                # Material set 500: requires Goods:20680 x2
                (500, {"materialId01": 20680, "materialCate01": 4, "itemNum01": 2}),
                # Material set 501: missing material entity -> flagged
                (501, {"materialId01": 999999, "materialCate01": 4, "itemNum01": 1}),
            ],
        ),
    )
    _write_xml(
        reg / "ShopLineupParam.param.xml",
        _param(
            [
                ("equipId", "s32", 0),
                ("value", "s32", -1),
                ("mtrlId", "s32", -1),
                ("eventFlag_forRelease", "u32", 0),
                ("eventFlag_forStock", "u32", 0),
                ("sellQuantity", "s16", -1),
                ("equipType", "u8", 0),
                ("costType", "u8", 0),
                ("setNum", "u16", 1),
            ],
            [
                # Material + currency hybrid purchase, yields 3, infinite stock (-1)
                (10010, {"equipId": 3120000, "equipType": 0, "value": 5000, "mtrlId": 500, "sellQuantity": -1, "setNum": 3, "costType": 0}),
                # Pure material exchange, limited stock 1
                (10011, {"equipId": 1500, "equipType": 2, "value": 0, "mtrlId": 500, "sellQuantity": 1, "setNum": 1, "costType": 0}),
                # Missing material entity -> recorded issue
                (10012, {"equipId": 2000000, "equipType": 0, "value": 100, "mtrlId": 501, "sellQuantity": 1, "setNum": 1, "costType": 0}),
                # Omnipotent merchant (>= 9080000) -> excluded from per-item routes
                (9100001, {"equipId": 3120000, "equipType": 0, "value": 10, "mtrlId": -1, "sellQuantity": -1, "setNum": 1, "costType": 0}),
            ],
        ),
    )
    # ItemLotParam_map: slot 1 valid (weight 1000), slot 2 zero-weight (0 -> rejected)
    _write_xml(
        reg / "ItemLotParam_map.param.xml",
        _param(
            [
                ("getItemFlagId", "u32", 0),
                ("lotItemId01", "s32", 0),
                ("lotItemCategory01", "s32", 0),
                ("lotItemNum01", "u8", 1),
                ("lotItemBasePoint01", "u16", 0),
                ("cumulateLotPoint01", "u16", 0),
                ("lotItemId02", "s32", 0),
                ("lotItemCategory02", "s32", 0),
                ("lotItemNum02", "u8", 1),
                ("lotItemBasePoint02", "u16", 0),
                ("cumulateLotPoint02", "u16", 0),
            ],
            [
                (
                    50000,
                    {
                        "getItemFlagId": 123456,
                        "lotItemId01": 3120000,
                        "lotItemCategory01": 2,
                        "lotItemNum01": 1,
                        "lotItemBasePoint01": 1000,
                        "lotItemId02": 2000000,
                        "lotItemCategory02": 2,
                        "lotItemNum02": 1,
                        "lotItemBasePoint02": 0,
                        "cumulateLotPoint02": 0,
                    },
                ),
            ],
        ),
    )
    # ItemLotParam_enemy + NpcParam: group boundary expansion + unnamed enemy
    _write_xml(
        reg / "NpcParam.param.xml",
        _param(
            [("nameId", "s32", -1), ("itemLotId_enemy", "s32", -1), ("itemLotId_map", "s32", -1)],
            [
                # Unnamed enemy (nameId=-1) referencing enemy lot 70000 (which expands to 70001, stops at referenced 70002)
                (90100, {"nameId": -1, "itemLotId_enemy": 70000}),
                (90200, {"nameId": -1, "itemLotId_enemy": 70002}),
            ],
        ),
    )
    _write_xml(
        reg / "ItemLotParam_enemy.param.xml",
        _param(
            [
                ("lotItemId01", "s32", 0),
                ("lotItemCategory01", "s32", 0),
                ("lotItemNum01", "u8", 1),
                ("lotItemBasePoint01", "u16", 0),
                ("cumulateLotPoint01", "u16", 0),
            ],
            [
                (70000, {"lotItemId01": 3120000, "lotItemCategory01": 2, "lotItemNum01": 1, "lotItemBasePoint01": 100}),
                (70001, {"lotItemId01": 1500, "lotItemCategory01": 4, "lotItemNum01": 1, "lotItemBasePoint01": 50}),
                # 70002 is another root -> must NOT leak into 70000's group!
                (70002, {"lotItemId01": 2000000, "lotItemCategory01": 2, "lotItemNum01": 1, "lotItemBasePoint01": 100}),
            ],
        ),
    )

    out_db = tmp_path / "std.sqlite3"
    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    baseline = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    with create_store(out_db) as db:
        Writer(
            db,
            ReleaseSpec(identity=baseline, scope="excerpt", languages=("zh-CN", "en"), label_en="Base Game"),
        ).bind("0" * 64, "1" * 64)
        writer = Writer(
            db,
            ReleaseSpec(
                identity=owner,
                baseline=baseline,
                scope="overlay",
                languages=("zh-CN", "zh-Hant"),
                label_en="The Hollow Throne Mod",
            ),
        )
        report = import_tht_standard(writer, decoded)
        writer.bind("2" * 64, "3" * 64)

    con = sqlite3.connect(out_db)
    con.row_factory = sqlite3.Row
    # 1. Shop 10010 has both currency (5000 runes) and material (er:goods:20680 x2) and output_quantity=3, repeatable=1
    conds_10010 = [dict(r) for r in con.execute("SELECT * FROM conditions WHERE route LIKE '%:shop:10010' ORDER BY position").fetchall()]
    assert any(c["currency"] == "runes" and c["quantity"] == 5000 and c["output_quantity"] == 3 for c in conds_10010)
    assert any(c["entity"] == "er:goods:20680" and c["quantity"] == 2 for c in conds_10010)
    r_10010 = con.execute("SELECT repeatable FROM routes WHERE id LIKE '%:shop:10010'").fetchone()
    assert r_10010["repeatable"] == 1

    # 1b. Shop 10011 is pure material exchange with stock limit 1 (repeatable=0)
    conds_10011 = [dict(r) for r in con.execute("SELECT * FROM conditions WHERE route LIKE '%:shop:10011' ORDER BY position").fetchall()]
    assert any(c["entity"] == "er:goods:20680" and c["quantity"] == 2 for c in conds_10011)
    assert any(c["currency"] == "stock_limit" and c["quantity"] == 1 for c in conds_10011)
    assert not any(c["currency"] == "runes" for c in conds_10011)
    r_10011 = con.execute("SELECT repeatable FROM routes WHERE id LIKE '%:shop:10011'").fetchone()
    assert r_10011["repeatable"] == 0

    # 2. Omnipotent merchant 9100001 must NOT be in routes
    assert con.execute("SELECT count(*) FROM routes WHERE id LIKE '%:shop:9100001'").fetchone()[0] == 0

    # 3. Map lot zero-weight slot 2 must NOT be published
    map_routes = [dict(r) for r in con.execute("SELECT id, entity FROM routes WHERE id LIKE '%:map_lot:50000:%'").fetchall()]
    assert [r["entity"] for r in map_routes] == ["er:weapon:3120000"]
    assert report["sources"]["ItemLotParam_map"]["rejection_reasons"].get("zero_weight_slot", 0) >= 1

    # 4. Unnamed enemy drop creates verifiable enemy_drop routes respecting group boundaries (70000 -> 70000+70001 only)
    enemy_routes = [dict(r) for r in con.execute("SELECT id, entity, param_row FROM routes WHERE method='enemy_drop'").fetchall()]
    assert any(r["entity"] == "er:weapon:3120000" for r in enemy_routes)
    assert any(r["entity"] == "er:accessory:1500" for r in enemy_routes)
    # 70002 is under its own group, not merged into 70000
    assert any(r["entity"] == "er:weapon:2000000" and r["param_row"] == "70002" for r in enemy_routes)
    assert not any(r["entity"] == "er:weapon:2000000" and r["param_row"] == "70000" for r in enemy_routes)
    con.close()


def test_overlay_v2_route_inheritance_partial_override_and_replacement_blocking(tmp_path: Path) -> None:
    from elden_rag.storage.overlay import (
        OVERLAY_FORMAT_VERSION_V2,
        create_overlay_runtime_db,
        open_overlay_runtime_connection,
        sha256_file,
    )

    # Create minimal base detail DB with 3 vanilla routes
    base_db = tmp_path / "base.sqlite3"
    bcon = sqlite3.connect(base_db)
    bcon.executescript(
        """
        CREATE TABLE build_manifest (build_id TEXT PRIMARY KEY, schema_version INTEGER, manifest_sha256 TEXT, manifest_json TEXT);
        CREATE TABLE entities (build_id TEXT, entity_id TEXT, game_id TEXT, entity_type TEXT, subcategory TEXT, name_zh TEXT, name_en TEXT, name_zh_normalized TEXT, name_en_normalized TEXT, identity_id TEXT, form_id TEXT, identity_primary INTEGER, is_dlc INTEGER, description TEXT, verification_status TEXT, source_refs_json TEXT);
        CREATE TABLE aliases (alias_id TEXT, build_id TEXT, entity_id TEXT, alias TEXT, alias_normalized TEXT, alias_type TEXT, source_refs_json TEXT);
        CREATE TABLE stats (stat_id TEXT, build_id TEXT, entity_id TEXT, game_version TEXT, context TEXT, damage_types_json TEXT, requirements_json TEXT, scaling_json TEXT, weight REAL, fp_cost REAL, stamina_cost REAL, status_buildup_json TEXT, upgrade_level INTEGER, affinity TEXT, source_refs_json TEXT);
        CREATE TABLE acquisitions (acquisition_id TEXT, build_id TEXT, entity_id TEXT, region TEXT, location TEXT, acquisition_type TEXT, source_entity_id TEXT, requirements_json TEXT, prerequisites_json TEXT, earliest_stage TEXT, is_repeatable INTEGER, local_param_row_id TEXT, source_flag_id TEXT, source_record_id TEXT, source_tags_json TEXT, verification_status TEXT, source_refs_json TEXT);
        CREATE TABLE chunks (chunk_id TEXT, build_id TEXT, evidence_id TEXT, content_type TEXT, category TEXT, subcategory TEXT, title TEXT, text TEXT, language TEXT, document_ids_json TEXT, document_spans_json TEXT, overlap_document_ids_json TEXT, source_refs_json TEXT, game_version TEXT, strength TEXT, publicly_releasable INTEGER, sequence_index INTEGER, sequence_count INTEGER);
        CREATE TABLE chunk_entities (build_id TEXT, chunk_id TEXT, entity_id TEXT, method TEXT, matched_value TEXT, confidence REAL);
        CREATE TABLE sources (build_id TEXT, source_id TEXT, kind TEXT, path TEXT, revision TEXT, captured_at TEXT, game_version TEXT, license TEXT, usage_restrictions TEXT);
        CREATE TABLE facts (fact_id TEXT, build_id TEXT, entity_id TEXT, fact_type TEXT, value TEXT, source_refs_json TEXT);
        CREATE TABLE relations (relation_id TEXT, build_id TEXT, source_entity_id TEXT, target_entity_id TEXT, relation_type TEXT, directionality TEXT, confidence REAL, assertion_type TEXT, note TEXT, source_refs_json TEXT);
        CREATE TABLE skill_reference_values (reference_id TEXT, build_id TEXT, entity_id TEXT, source_kind TEXT, display_order INTEGER, weapon_type TEXT, action_label TEXT, motion_value_display TEXT, stamina_display TEXT, poise_display TEXT, attack_display TEXT, special_modifier_display TEXT, stance_damage_display TEXT, damage_type_display TEXT, notes TEXT, game_version TEXT, source_credit TEXT, verification_status TEXT, source_refs_json TEXT);
        CREATE TABLE weapon_skill_relations (relation_id TEXT, build_id TEXT, weapon_entity_id TEXT, skill_entity_id TEXT, binding_kind TEXT, is_primary INTEGER, slot_role TEXT, is_default INTEGER, is_replaceable INTEGER, compatibility_category TEXT, resolution_status TEXT, canonical_target TEXT, source_refs_json TEXT);
        CREATE TABLE creature_drop_relations (relation_id TEXT, build_id TEXT, creature_entity_id TEXT, item_entity_id TEXT, relation TEXT, npc_param_row_ids_json TEXT, item_lot_row_ids_json TEXT, source_refs_json TEXT);
        CREATE TABLE detail_records (record_id TEXT, build_id TEXT, entity_id TEXT, detail_kind TEXT, game_version TEXT, context TEXT, formula_version TEXT, base_json TEXT, computed_json TEXT, effects_json TEXT, source_refs_json TEXT);
        CREATE TABLE recipes (recipe_id TEXT, build_id TEXT, product_entity_id TEXT, output_quantity INTEGER, game_version TEXT, unlock_entity_id TEXT, unlock_status TEXT, notes TEXT, source_refs_json TEXT);
        CREATE TABLE recipe_ingredients (recipe_id TEXT, build_id TEXT, material_entity_id TEXT, quantity INTEGER, source_refs_json TEXT);
        CREATE TABLE enrichments (build_id TEXT, entity_id TEXT, kind TEXT, data_json TEXT, source_refs_json TEXT, visibility TEXT);
        CREATE TABLE character_directory (build_id TEXT, entity_id TEXT, classification TEXT, review_status TEXT, review_note TEXT, relation_review TEXT, relation_review_result TEXT, source_refs_json TEXT);
        CREATE TABLE character_relationships (relationship_id TEXT, build_id TEXT, source_entity_id TEXT, target_entity_id TEXT, relationship_type TEXT, directionality TEXT, confidence REAL, assertion_type TEXT, evidence_json TEXT, source_refs_json TEXT, visibility TEXT);
        CREATE TABLE quest_lines (build_id TEXT, quest_id TEXT, entity_id TEXT, data_json TEXT, source_refs_json TEXT);
        CREATE TABLE quest_mentions (build_id TEXT, mention_id TEXT, entity_id TEXT, quest_id TEXT, stage_id TEXT, data_json TEXT, source_refs_json TEXT);
        """
    )
    bcon.execute("INSERT INTO build_manifest VALUES('p5-base', 2, '0', '{}')")
    bcon.execute(
        "INSERT INTO entities VALUES('p5-base','er:weapon:1','Weapon:1','weapon','sword','长剑','Longsword','长剑','longsword',NULL,NULL,1,0,'desc','verified','[]')"
    )
    bcon.execute(
        "INSERT INTO entities VALUES('p5-base','er:goods:232000','Goods:232000','spirit_ash','spirit_ash','腐败野狗','Rotten Stray','腐败野狗','rotten stray',NULL,NULL,1,0,'old ash','verified','[]')"
    )
    # Vanilla acquisitions:
    # 1. er:weapon:1 map pickup with region/location -> should inherit verbatim
    bcon.execute(
        "INSERT INTO acquisitions VALUES('van:lot:100','p5-base','er:weapon:1','Limgrave','Stormveil Castle','pickup','er:character:old_npc','[]','[]','early_limgrave',0,'100','5001','100','[]','verified','[]')"
    )
    # 2. er:weapon:1 shop with unlock flag -> unlock flag changes in mod -> earliest_stage MUST clear (not COALESCE)
    bcon.execute(
        "INSERT INTO acquisitions VALUES('van:shop:200','p5-base','er:weapon:1','Roundtable Hold','Twin Maiden Husks','merchant','er:character:husks','[{\"currency\":\"runes\",\"quantity\":1000}]','[]','mid_game',1,'200','6001','200','[]','verified','[]')"
    )
    # 3. er:goods:232000 (replaced in mod by Melina) -> MUST NOT inherit vanilla Caelid location!
    bcon.execute(
        "INSERT INTO acquisitions VALUES('van:lot:232','p5-base','er:goods:232000','Caelid','Sellia Crystal Tunnel','pickup',NULL,'[]','[]','early_caelid',0,'232','7001','232','[]','verified','[]')"
    )
    bcon.commit()
    bcon.close()

    base_sha = sha256_file(base_db)
    ov_db = tmp_path / "ov2.sqlite3"
    create_overlay_runtime_db(
        ov_db,
        build_id="p5-mod-v2",
        schema_version=2,
        dataset_id="the-hollow-throne",
        release_version="tht-v2-test",
        game_id="eldenring",
        mode="standard",
        base_release_id="eldenring:1.17.1",
        base_build_id="p5-base",
        base_db_path=base_db,
        base_db_sha256=base_sha,
        baseline_manifest_path=None,
        baseline_manifest_sha256="0" * 64,
        format_version=OVERLAY_FORMAT_VERSION_V2,
        members=[
            {
                "entity_id": "er:weapon:1",
                "base_entity_id": "er:weapon:1",
                "storage_mode": "field_override",
                "diff_status": "modified",
                "mapping_status": "matched",
                "reuse_reason": "same_entity",
            },
            {
                "entity_id": "er:goods:232000",
                "base_entity_id": "er:goods:232000",
                "storage_mode": "local_full",
                "diff_status": "added",
                "mapping_status": "new",
                "reuse_reason": "replaced_spirit_ash",
            },
        ],
        local_entities=[
            {
                "entity_id": "er:goods:232000",
                "game_id": "Goods:232000",
                "entity_type": "spirit_ash",
                "subcategory": "spirit_ash",
                "name_zh": "梅琳娜的骨灰",
                "name_en": None,
                "name_zh_normalized": "梅琳娜的骨灰",
                "name_en_normalized": None,
                "identity_id": None,
                "form_id": None,
                "identity_primary": 1,
                "is_dlc": None,
                "description": "新骨灰",
                "verification_status": "verified",
                "source_refs": [],
            }
        ],
        acquisitions_removed=["van:lot:100", "van:shop:200", "van:lot:232"],
        acquisitions_linked=[
            # Inherited route with provider downgraded (no unique target NPC in mod -> clear source_entity_id)
            {
                "acquisition_id": "tht:v2:lot:100:1",
                "base_acquisition_id": "van:lot:100",
                "entity_id": "er:weapon:1",
                "link_kind": "route_inherit_v2",
                "slot_or_cost_type": "1",
                "output_quantity": 1,
                "is_repeatable": 0,
                "region_mode": "inherit",
                "location_mode": "inherit",
                "source_entity_mode": "clear",
                "earliest_stage_mode": "inherit",
                "requirements_mode": "inherit",
                "prerequisites_mode": "inherit",
                "source_record_id": "ItemLotParam_map:100:1",
                "match_basis": "v2_exact_inherit_provider_cleared",
            },
            # Partial override: unlock flag changed -> explicitly clears obsolete earliest_stage!
            {
                "acquisition_id": "tht:v2:shop:200",
                "base_acquisition_id": "van:shop:200",
                "entity_id": "er:weapon:1",
                "link_kind": "route_partial_v2",
                "slot_or_cost_type": "0",
                "output_quantity": 1,
                "is_repeatable": 1,
                "region_mode": "inherit",
                "location_mode": "inherit",
                "source_entity_mode": "set",
                "source_entity_val": "er:npc:husks_mod",
                "earliest_stage_mode": "clear",
                "requirements_mode": "set",
                "requirements_override_json": json.dumps([{"currency": "runes", "quantity": 2500}], ensure_ascii=False),
                "prerequisites_mode": "set",
                "prerequisites_override_json": json.dumps([{"summary_zh": "需特定解锁条件"}], ensure_ascii=False),
                "source_flag_override": "9999",
                "source_record_id": "ShopLineupParam:200",
                "match_basis": "v2_partial_unlock_and_price_changed",
            },
        ],
        acquisition_decisions=[
            {
                "route_key": "ItemLotParam_map:100:slot1:er:weapon:1",
                "entity_id": "er:weapon:1",
                "decision": "inherit",
                "base_acquisition_id": "van:lot:100",
                "mod_acquisition_id": "tht:v2:lot:100:1",
                "reason": "exact_match_provider_cleared",
                "evidence_json": "{}",
            },
            {
                "route_key": "ItemLotParam_map:232:slot1:er:goods:232000",
                "entity_id": "er:goods:232000",
                "decision": "local_only",
                "base_acquisition_id": "van:lot:232",
                "mod_acquisition_id": None,
                "reason": "replaced_entity_blocks_inheritance",
                "evidence_json": "{}",
            },
        ],
    )

    con, meta = open_overlay_runtime_connection(ov_db)
    try:
        assert meta["format_version"] == OVERLAY_FORMAT_VERSION_V2
        rows = {
            r["acquisition_id"]: dict(r)
            for r in con.execute("SELECT * FROM acquisitions ORDER BY acquisition_id").fetchall()
        }
        from elden_rag.storage.detail_repository import DetailReadOnlyRepository

        class MountedRepository(DetailReadOnlyRepository):
            def __init__(self) -> None:
                self._overlay_mode = True
                self._overlay_base_info = meta
                self._overlay_has_acq_linked = meta["has_acq_linked"]

            @property
            def build_id(self) -> str:
                return "p5-mod-v2"

            def _ro_conn(self) -> sqlite3.Connection:
                return con

        direct = MountedRepository().acquisitions_for_entities(["er:weapon:1"])
        assert {r["acquisition_id"] for r in direct["er:weapon:1"]} == set(rows)

        # Inherited route preserves vanilla region, location, earliest_stage, clears unmapped source_entity_id
        r1 = rows["tht:v2:lot:100:1"]
        assert r1["region"] == "Limgrave"
        assert r1["location"] == "Stormveil Castle"
        assert r1["earliest_stage"] == "early_limgrave"
        assert r1["source_entity_id"] is None

        # Partial override preserves region/location, remaps source_entity_id, overrides price, and CLEARS stale earliest_stage
        r2 = rows["tht:v2:shop:200"]
        assert r2["region"] == "Roundtable Hold"
        assert r2["location"] == "Twin Maiden Husks"
        assert r2["source_entity_id"] == "er:npc:husks_mod"
        assert r2["earliest_stage"] is None
        assert "2500" in r2["requirements_json"]

        # Replaced Melina spirit ash must NOT expose vanilla Sellia Crystal Tunnel route
        melina_rows = [r for r in rows.values() if r["entity_id"] == "er:goods:232000"]
        assert melina_rows == []
    finally:
        con.close()

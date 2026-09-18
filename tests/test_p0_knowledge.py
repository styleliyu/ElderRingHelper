from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_p0_knowledge.py"
SPEC = importlib.util.spec_from_file_location("p0", SCRIPT)
assert SPEC and SPEC.loader
p0 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(p0)


class P0KnowledgeTests(unittest.TestCase):
    def test_contexts_are_explicit(self) -> None:
        self.assertEqual(p0.CONTEXTS, {"shared", "pve", "pvp"})

    def test_pve_filter_excludes_pvp(self) -> None:
        records = [{"context": "shared"}, {"context": "pve"}, {"context": "pvp"}]
        self.assertEqual(p0.pve_visible(records), records[:2])

    def test_fire_subtypes_are_distinct(self) -> None:
        self.assertEqual(p0.fire_subtype("黑焰祷告"), "black_flame")
        self.assertEqual(p0.fire_subtype("癫火祷告"), "frenzied_flame")
        self.assertEqual(p0.fire_subtype("熔岩魔法"), "magma")
        self.assertEqual(p0.fire_subtype("火焰壶"), "fire")

    def test_unknown_numeric_value_is_not_zero(self) -> None:
        self.assertIsNone(p0.number(None))
        self.assertIsNone(p0.number(""))

    def test_weapon_status_buildup_resolves_all_supported_sp_effect_fields(self) -> None:
        weapon = {
            "spEffectBehaviorId0": "10",
            "spEffectBehaviorId1": "11",
            "spEffectBehaviorId2": "-1",
        }
        effects = {
            "10": {"freezeAttackPower": "55", "bloodAttackPower": "20"},
            "11": {"diseaseAttackPower": "50", "bloodAttackPower": "30"},
        }

        self.assertEqual(
            p0.weapon_status_buildup(weapon, effects),
            {"frost": 55, "bleed": 50, "scarlet_rot": 50},
        )

    def test_weapon_status_buildup_ignores_missing_non_positive_effects(self) -> None:
        weapon = {"spEffectBehaviorId0": "0", "spEffectBehaviorId1": "99"}
        effects = {"99": {"poizonAttackPower": "0", "curseAttackPower": "-1"}}

        self.assertEqual(p0.weapon_status_buildup(weapon, effects), {})

    def test_entity_type_contract_contains_requested_types(self) -> None:
        required = {
            "character", "creature", "boss", "weapon", "armor", "shield", "talisman",
            "sorcery", "incantation", "ash_of_war", "spirit_ash", "consumable",
            "material", "location",
            "skill",
        }
        self.assertTrue(required <= p0.ENTITY_TYPES)

    def test_full_item_id_decodes_to_stable_entity_id(self) -> None:
        self.assertEqual(p0.decode_full_item_id(2140000), "er:weapon:2140000")
        self.assertEqual(p0.decode_full_item_id((4 << 28) | 6050), "er:goods:6050")
        self.assertIsNone(p0.decode_full_item_id((3 << 28) | 1))

    def test_local_param_item_categories_are_explicit(self) -> None:
        self.assertEqual(p0.ITEM_LOT_PREFIXES[1], "goods")
        self.assertEqual(p0.ITEM_LOT_PREFIXES[2], "weapon")
        self.assertEqual(p0.ITEM_LOT_PREFIXES[4], "accessory")
        self.assertEqual(p0.SHOP_PREFIXES[3], "goods")

    def test_creature_drop_relations_use_exact_name_and_omit_probability(self) -> None:
        entities = [
            {
                "entity_id": "er:npc:10",
                "game_id": "Npc:10",
                "entity_type": "creature",
                "name_en": "Test Creature",
            },
            {
                "entity_id": "er:weapon:20",
                "game_id": "Weapon:20",
                "entity_type": "weapon",
                "name_en": "Test Weapon",
            },
        ]
        npc_rows = {
            "100": {
                "nameId": "0",
                "paramdexName": "Test Creature (Region Variant)",
                "itemLotId_enemy": "500",
            }
        }
        lot_rows = {
            "500": {
                "lotItemCategory01": "2",
                "lotItemId01": "20",
                "lotItemBasePoint01": "5",
            }
        }
        config = {
            "captured_at": "2026-09-18",
            "game_version": "test",
            "sources": {
                "local_regulation": {
                    "kind": "fact",
                    "path": "fixture",
                    "revision": "fixture",
                    "license": "test",
                    "usage_restrictions": "test",
                }
            },
        }
        with patch.object(p0, "load_param", side_effect=(npc_rows, lot_rows)):
            records, audit = p0.build_creature_drop_relations(entities, config)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["creature_entity_id"], "er:npc:10")
        self.assertEqual(records[0]["item_entity_id"], "er:weapon:20")
        self.assertNotIn("drop_rate", records[0])
        self.assertNotIn("lotItemBasePoint01", records[0])
        self.assertEqual(audit["resolved_by_unique_exact_english_name"], 1)

    def test_acquisition_type_uses_structured_evidence(self) -> None:
        self.assertEqual(p0.acquisition_type(["Shop"], None), "merchant")
        self.assertEqual(p0.acquisition_type(["Boss"], "map"), "boss_reward")
        self.assertEqual(p0.acquisition_type([], "enemy"), "enemy_drop")
        self.assertEqual(p0.acquisition_type([], "map"), "pickup")
        self.assertEqual(p0.acquisition_type([], None), "unknown")

    def test_randomizer_sweep_note_is_removed_from_location(self) -> None:
        source = "Liurnia :: Item - near Grace, may be sweep-granted by Boss (m10) [f123]"
        self.assertEqual(p0.clean_location_description(source), "Liurnia :: Item - near Grace")

    def test_error_and_dummy_names_are_placeholders(self) -> None:
        self.assertTrue(p0.is_placeholder_name("[ERROR]"))
        self.assertTrue(p0.is_placeholder_name("[ERROR]unused weapon"))
        self.assertTrue(p0.is_placeholder_name("DLC dummy"))
        self.assertFalse(p0.is_placeholder_name("错误示范"))

    def test_relationship_builder_verifies_quote_and_direction(self) -> None:
        entities = [
            {"entity_id": "er:npc:1", "entity_type": "character", "name_zh": "甲", "name_en": None},
            {"entity_id": "er:npc:2", "entity_type": "boss", "name_zh": "乙", "name_en": None},
        ]
        config = {
            "captured_at": "2026-09-12",
            "relationship_types": {"serves": {"category": "allegiance", "directionality": "directed"}},
            "records": [{
                "relationship_id": "rel:test",
                "source_entity_id": "er:npc:1",
                "relationship_type": "serves",
                "target_entity_id": "er:npc:2",
                "confidence": 1.0,
                "assertion_type": "direct_fact",
                "evidence": [{"document_id": "doc:1", "quote": "甲侍奉乙"}],
            }],
        }
        document = {
            "id": "doc:1",
            "text": "甲侍奉乙。",
            "source": {"dataset": "fixture", "file": "fixture.json", "revision": "abc", "license": "test"},
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "relationships.json"
            documents_path = root / "documents.jsonl"
            config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            documents_path.write_text(json.dumps(document, ensure_ascii=False) + "\n", encoding="utf-8")
            records, audit = p0.build_character_relationships(entities, config_path, documents_path)
        self.assertEqual(records[0]["directionality"], "directed")
        self.assertEqual(records[0]["evidence"][0]["quote"], "甲侍奉乙")
        self.assertEqual(audit["source_quotes_verified"], 1)

    def test_relationship_builder_rejects_unverified_quote(self) -> None:
        entities = [
            {"entity_id": "er:npc:1", "entity_type": "character", "name_zh": "甲", "name_en": None},
            {"entity_id": "er:npc:2", "entity_type": "character", "name_zh": "乙", "name_en": None},
        ]
        config = {
            "captured_at": "2026-09-12",
            "relationship_types": {"hostile_to": {"category": "hostility", "directionality": "symmetric"}},
            "records": [{
                "relationship_id": "rel:test",
                "source_entity_id": "er:npc:1",
                "relationship_type": "hostile_to",
                "target_entity_id": "er:npc:2",
                "confidence": 0.8,
                "assertion_type": "plot_inference",
                "inference_note": "测试",
                "evidence": [{"document_id": "doc:1", "quote": "不存在的引文"}],
            }],
        }
        document = {"id": "doc:1", "text": "另一段原文", "source": {}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "relationships.json"
            documents_path = root / "documents.jsonl"
            config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            documents_path.write_text(json.dumps(document, ensure_ascii=False) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "引文不在原文中"):
                p0.build_character_relationships(entities, config_path, documents_path)


if __name__ == "__main__":
    unittest.main()

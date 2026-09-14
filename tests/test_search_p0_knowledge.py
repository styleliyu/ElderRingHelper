from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "search_p0_knowledge.py"
SPEC = importlib.util.spec_from_file_location("p0_search", SCRIPT)
assert SPEC and SPEC.loader
search = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(search)


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )


class QueryExpansionTests(unittest.TestCase):
    def test_build_suffix_is_removed_for_any_theme(self) -> None:
        self.assertIn("火焰", search.expanded_query_terms("火焰流"))
        self.assertIn("出血", search.expanded_query_terms("出血构筑"))

    def test_specific_fire_subtype_does_not_expand_to_generic_fire(self) -> None:
        terms = search.expanded_query_terms("black flame")
        self.assertIn("黑焰", terms)
        self.assertNotIn("fire", terms)

    def test_english_alias_expansion_uses_token_boundaries(self) -> None:
        self.assertNotIn("火焰", search.expanded_query_terms("bonfire"))
        self.assertNotIn("力量", search.expanded_query_terms("frost"))

    def test_latin_entity_matching_uses_token_boundaries(self) -> None:
        self.assertTrue(search.normalized_contains("rennala queen", "rennala"))
        self.assertFalse(search.normalized_contains("rennala queen", "renna"))

    def test_empty_query_is_rejected(self) -> None:
        self.assertEqual(search.expanded_query_terms("  "), [])

    def test_type_filter_accepts_groups_and_specific_types(self) -> None:
        self.assertEqual(search.parse_entity_types("地点"), {"location"})
        self.assertEqual(search.parse_entity_types("武器,祷告"), {"weapon", "incantation"})
        self.assertEqual(search.parse_entity_types("生物"), {"creature", "boss"})
        self.assertEqual(search.parse_entity_types("职业"), {"starting_class"})


class KnowledgeSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        entities = [
            {
                "entity_id": "er:goods:6050",
                "entity_type": "incantation",
                "subcategory": "incantation",
                "name_zh": "火焰啊，赐予我力量！",
                "name_en": "Flame, Grant Me Strength",
                "aliases": [],
                "is_dlc": False,
                "description": "能提升物理与火属性攻击力。",
            },
            {
                "entity_id": "er:accessory:2190",
                "entity_type": "talisman",
                "subcategory": "talisman",
                "name_zh": "咆哮链坠",
                "name_en": "Roar Medallion",
                "aliases": [],
                "is_dlc": False,
                "description": "背景中提到了火焰。",
            },
            {
                "entity_id": "er:place:100",
                "entity_type": "location",
                "subcategory": "place_name",
                "name_zh": "宁姆格福",
                "name_en": "Limgrave",
                "aliases": [],
                "is_dlc": False,
                "description": None,
            },
            {
                "entity_id": "er:npc:110600",
                "game_id": "Npc:110600",
                "entity_type": "character",
                "subcategory": "character",
                "name_zh": "魔女菈妮",
                "name_en": "Ranni the Witch",
                "aliases": ["菈妮", "Ranni"],
                "identity_id": "er:identity:ranni",
                "identity_primary": True,
                "evidence_aliases": ["菈妮", "Ranni"],
                "is_dlc": False,
                "description": None,
            },
            {
                "entity_id": "er:npc:110601",
                "game_id": "Npc:110601",
                "entity_type": "character",
                "subcategory": "character",
                "name_zh": "魔女菈妮",
                "name_en": "Ranni the Witch",
                "aliases": ["菈妮", "Ranni"],
                "identity_id": "er:identity:ranni",
                "identity_primary": False,
                "evidence_aliases": [],
                "is_dlc": False,
                "description": None,
            },
            {
                "entity_id": "er:npc:904730000",
                "game_id": "Npc:904730000",
                "entity_type": "boss",
                "subcategory": "boss",
                "name_zh": "“碎星”拉塔恩",
                "name_en": "Starscourge Radahn",
                "aliases": ["拉塔恩", "碎星拉塔恩", "Radahn"],
                "identity_id": "er:identity:radahn",
                "form_id": "starscourge",
                "identity_primary": True,
                "evidence_aliases": ["拉塔恩", "碎星拉塔恩", "Radahn"],
                "is_dlc": False,
                "description": None,
            },
            {
                "entity_id": "er:npc:905220000",
                "game_id": "Npc:905220000",
                "entity_type": "boss",
                "subcategory": "boss",
                "name_zh": "“约定之王”拉塔恩",
                "name_en": "Promised Consort Radahn",
                "aliases": ["拉塔恩", "约定之王拉塔恩", "Radahn"],
                "identity_id": "er:identity:radahn",
                "form_id": "promised_consort",
                "identity_primary": False,
                "evidence_aliases": ["约定之王拉塔恩", "Promised Consort Radahn"],
                "is_dlc": True,
                "description": None,
            },
            {
                "entity_id": "er:npc:905220001",
                "game_id": "Npc:905220001",
                "entity_type": "boss",
                "subcategory": "boss",
                "name_zh": "“米凯拉的王”拉塔恩",
                "name_en": "Radahn, Consort of Miquella",
                "aliases": ["拉塔恩", "米凯拉的王拉塔恩", "Radahn"],
                "identity_id": "er:identity:radahn",
                "form_id": "consort_of_miquella",
                "identity_primary": False,
                "evidence_aliases": ["米凯拉的王拉塔恩", "Radahn, Consort of Miquella"],
                "is_dlc": True,
                "description": None,
            },
            {
                "entity_id": "er:weapon:1010000",
                "game_id": "Weapon:1010000",
                "entity_type": "weapon",
                "subcategory": "weapon",
                "name_zh": "黑刀",
                "name_en": "Black Knife",
                "aliases": [],
                "is_dlc": False,
                "description": "过去曾用于阴谋之夜的黑刀。",
            },
            {
                "entity_id": "er:npc:902100300",
                "game_id": "Npc:902100300",
                "entity_type": "creature",
                "subcategory": "unresolved_actor_name",
                "name_zh": "黑刀刺客",
                "name_en": "Black Knife Assassin",
                "aliases": [],
                "is_dlc": False,
                "description": None,
            },
            {
                "entity_id": "er:npc:902100301",
                "game_id": "Npc:902100301",
                "entity_type": "creature",
                "subcategory": "unresolved_actor_name",
                "name_zh": "黑刀刺客",
                "name_en": "Black Knife Assassin",
                "aliases": [],
                "is_dlc": False,
                "description": None,
            },
            {
                "entity_id": "er:place:200",
                "game_id": "Place:200",
                "entity_type": "location",
                "subcategory": "place_name",
                "name_zh": "黑刀地下墓地",
                "name_en": "Black Knife Catacombs",
                "aliases": [],
                "is_dlc": False,
                "description": None,
            },
            {
                "entity_id": "er:place:201",
                "game_id": "Place:201",
                "entity_type": "location",
                "subcategory": "place_name",
                "name_zh": "黑刀地下墓地",
                "name_en": "Black Knife Catacombs",
                "aliases": [],
                "is_dlc": True,
                "description": None,
            },
            {
                "entity_id": "er:goods:999999",
                "game_id": "Goods:999999",
                "entity_type": "item",
                "subcategory": "item",
                "name_zh": "[ERROR]",
                "name_en": "[ERROR]unused",
                "aliases": [],
                "is_dlc": False,
                "description": "火焰测试占位项",
            },
        ]
        for entity in entities:
            entity["source_refs"] = [{"source_id": "fixture_game_text", "revision": "test"}]
        stats = [
            {"entity_id": "er:goods:6050", "context": "shared", "fp_cost": 28},
            {"entity_id": "er:goods:6050", "context": "pvp", "fp_cost": 99},
        ]
        acquisitions = [
            {
                "entity_id": "er:goods:6050",
                "region": "Limgrave",
                "location": "Limgrave :: near a grace",
                "acquisition_type": "pickup",
                "verification_status": "verified_item_id_with_derived_region",
            },
            {
                "entity_id": "er:goods:6050",
                "region": "Limgrave",
                "location": "Limgrave :: second copy",
                "acquisition_type": "pickup",
                "verification_status": "verified_item_id_with_derived_region",
            },
        ]
        tags = [
            {
                "entity_id": "er:goods:6050",
                "theme": "fire",
                "subtype": "fire",
                "relation": "fire_buff",
                "include_in_build": True,
                "basis": "game_text",
                "evidence": "提升火属性攻击力",
            },
            {
                "entity_id": "er:accessory:2190",
                "theme": "fire",
                "subtype": "fire",
                "relation": "lore_or_appearance_only",
                "include_in_build": False,
                "basis": "game_text",
                "evidence": "火焰",
            },
        ]
        for filename, records in (
            ("entities.jsonl", entities),
            ("pve_stats.jsonl", stats),
            ("acquisitions.jsonl", acquisitions),
            ("theme_tags.jsonl", tags),
        ):
            write_jsonl(root / filename, records)
        self.documents = root / "documents.jsonl"
        write_jsonl(self.documents, [
            {
                "id": "fixture:npc-dialogue:ranni",
                "title": "菈妮的对话",
                "category": "生物",
                "subcategory": "NPC对话",
                "text": "我伊吉长年侍奉菈妮大人，也曾见证碎星拉塔恩的战斗。",
                "source": {
                    "dataset": "fixture_game_text",
                    "file": "TalkMsg.fmg",
                    "table": "TalkMsg.fmg",
                    "revision": "test",
                    "license": "test",
                },
            },
            {
                "id": "fixture:world:black-knife",
                "title": "关于黑刀烙印",
                "category": "世界",
                "subcategory": "世界交互",
                "text": "交出黑刀烙印，调查黑刀刺客留下的线索。",
                "source": {
                    "dataset": "fixture_game_text",
                    "file": "EventTextForTalk.fmg",
                    "table": "EventTextForTalk.fmg",
                    "revision": "test",
                    "license": "test",
                },
            },
        ])
        self.store = search.KnowledgeStore(root, self.documents)

    def test_search_groups_entities_and_ranks_mechanical_match_first(self) -> None:
        result = self.store.search("火焰流", limit=10)
        items = result["groups"]["物品"]
        self.assertEqual(items[0]["entity_id"], "er:goods:6050")
        self.assertEqual(result["total_matches"]["物品"], 2)
        self.assertIn("主题标签", items[0]["matched_fields"])

    def test_default_stats_exclude_pvp_records(self) -> None:
        result = self.store.search("火焰", limit=1)
        self.assertEqual(result["groups"]["物品"][0]["pve_stats"], [
            {"entity_id": "er:goods:6050", "context": "shared", "fp_cost": 28}
        ])

    def test_chinese_region_name_finds_entities_acquired_in_english_region(self) -> None:
        result = self.store.search("宁姆格福", limit=10)
        item_ids = {record["entity_id"] for record in result["groups"]["物品"]}
        self.assertIn("er:goods:6050", item_ids)
        self.assertEqual(result["groups"]["地点"][0]["entity_id"], "er:place:100")

    def test_duplicate_acquisitions_do_not_multiply_relevance_score(self) -> None:
        result = self.store.search("宁姆格福", limit=10)
        item = next(record for record in result["groups"]["物品"] if record["entity_id"] == "er:goods:6050")
        self.assertEqual(item["matched_fields"], ["获取位置"])
        self.assertEqual(item["score"], 22)

    def test_entity_type_filter_is_applied(self) -> None:
        result = self.store.search("火焰", entity_types={"incantation"})
        self.assertEqual([record["entity_id"] for record in result["groups"]["物品"]], ["er:goods:6050"])

    def test_phase1_starting_classes_are_optional_search_records(self) -> None:
        documents = Path(self.temp.name) / "documents.jsonl"
        write_jsonl(documents, [{
            "id": "eldenring-api:classes:vagabond",
            "title": "流浪骑士",
            "category": "职业",
            "subcategory": "初始职业",
            "text": "流浪骑士\n\nVagabond\n\n身披厚实铠甲的骑士。",
            "metadata": {"stats": {"vigor": "15", "strength": "14"}},
        }])
        store = search.KnowledgeStore(Path(self.temp.name), documents)
        result = store.search("Vagabond")
        self.assertEqual(result["groups"]["职业"][0]["name_zh"], "流浪骑士")
        self.assertEqual(result["groups"]["职业"][0]["starting_stats"]["vigor"], "15")

    def test_placeholder_entities_are_excluded_defensively(self) -> None:
        result = self.store.search("火焰测试占位项")
        returned_ids = {
            entity_id
            for records in result["groups"].values()
            for record in records
            for entity_id in record["variant_entity_ids"]
        }
        self.assertNotIn("er:goods:999999", returned_ids)

    def test_ranni_acceptance_returns_character_dialogue_excerpt_and_sources(self) -> None:
        result = self.store.search("菈妮", limit=10)
        ranni = result["groups"]["人物"][0]
        self.assertEqual(ranni["entity_type"], "character")
        self.assertEqual(ranni["variant_count"], 2)
        self.assertEqual(len(ranni["variant_entity_ids"]), 2)
        self.assertTrue(any(item["evidence_type"] == "npc_dialogue" for item in ranni["text_evidence"]))
        self.assertTrue(ranni["original_excerpts"])
        self.assertTrue(ranni["source_refs"])
        self.assertIn("伊吉长年侍奉菈妮", ranni["display_excerpt"])
        self.assertTrue(ranni["relation_reasons"])

    def test_shared_identity_alias_does_not_attach_evidence_to_other_forms(self) -> None:
        result = self.store.search("菈妮", limit=20)
        boss_ids = {
            record["entity_id"]
            for record in result["groups"]["生物"]
        }
        self.assertIn("er:npc:904730000", boss_ids)
        self.assertNotIn("er:npc:905220000", boss_ids)
        self.assertNotIn("er:npc:905220001", boss_ids)

    def test_black_knife_acceptance_collapses_same_name_creatures(self) -> None:
        result = self.store.search("黑刀", limit=10)
        self.assertEqual(result["groups"]["物品"][0]["entity_id"], "er:weapon:1010000")
        assassin = next(item for item in result["groups"]["生物"] if item["name_zh"] == "黑刀刺客")
        self.assertEqual(assassin["variant_count"], 2)
        self.assertTrue(any(item["evidence_type"] == "world_text" for item in assassin["text_evidence"]))
        self.assertGreater(result["raw_matches"]["生物"], result["total_matches"]["生物"])

    def test_mixed_base_and_dlc_location_is_not_labeled_dlc_only(self) -> None:
        result = self.store.search("黑刀地下墓地", limit=10)
        location = result["groups"]["地点"][0]
        self.assertEqual(location["variant_count"], 2)
        self.assertFalse(location["is_dlc"])
        self.assertTrue(location["has_dlc_variants"])
        self.assertEqual(location["content_scope"], "mixed")

    def test_fire_acceptance_returns_original_excerpt_and_source_refs(self) -> None:
        result = self.store.search("火焰", limit=10)
        flame = next(item for item in result["groups"]["物品"] if item["entity_id"] == "er:goods:6050")
        self.assertTrue(any("火属性" in item["text"] for item in flame["original_excerpts"]))
        self.assertTrue(flame["source_refs"])


if __name__ == "__main__":
    unittest.main()

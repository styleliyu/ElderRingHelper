from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from build_p0_knowledge import (
    CONTEXTS, ENTITY_OVERRIDES_PATH, ENTITY_TYPES, OUTPUT,
    is_placeholder_name, pve_visible,
)
from search_p0_knowledge import KnowledgeStore, PHASE1_DOCUMENTS


def load_jsonl(name: str) -> list[dict]:
    path = OUTPUT / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def digest_outputs() -> dict[str, str]:
    result = {}
    for path in sorted(OUTPUT.glob("*")):
        if path.is_file():
            result[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def main() -> int:
    entities = load_jsonl("entities.jsonl")
    stats = load_jsonl("pve_stats.jsonl")
    acquisitions = load_jsonl("acquisitions.jsonl")
    reviews = load_jsonl("reviews.jsonl")
    tags = load_jsonl("theme_tags.jsonl")
    relationships = load_jsonl("character_relationships.jsonl")
    weapon_skill_bindings = load_jsonl("weapon_skill_relations.jsonl")
    skill_reference_values = load_jsonl("skill_reference_values.jsonl")
    creature_drop_relations = load_jsonl("creature_drop_relations.jsonl")
    entity_ids = [record["entity_id"] for record in entities]
    assert len(entity_ids) == len(set(entity_ids)), "实体 ID 重复"
    assert all(record["entity_type"] in ENTITY_TYPES for record in entities), "存在未知实体类型"
    assert not any(
        is_placeholder_name(record.get("name_zh")) or is_placeholder_name(record.get("name_en"))
        for record in entities
    ), "实体中仍有 [ERROR]/dummy 占位名称"
    overrides = json.loads(ENTITY_OVERRIDES_PATH.read_text(encoding="utf-8"))
    source_document_ids = {
        document_id
        for identity in overrides.get("identity_entities", [])
        for document_id in identity.get("evidence_document_ids", [])
    }
    phase1_document_ids = {
        json.loads(line)["id"]
        for line in PHASE1_DOCUMENTS.read_text(encoding="utf-8").splitlines()
        if line
    }
    phase1_documents = {
        document["id"]: document
        for document in (
            json.loads(line)
            for line in PHASE1_DOCUMENTS.read_text(encoding="utf-8").splitlines()
            if line
        )
    }
    assert source_document_ids <= phase1_document_ids, "人工身份记录引用了不存在的游戏原文"
    assert all(
        record.get("subcategory") == "lore_identity" and record.get("evidence_document_ids")
        for record in entities if record.get("game_id") is None
    ), "无游戏 ID 的身份记录缺少明确类型或原文锚点"

    for name, records in (("数值", stats), ("位置", acquisitions), ("评价", reviews), ("标签", tags)):
        missing = [record["entity_id"] for record in records if record["entity_id"] not in set(entity_ids)]
        assert not missing, f"{name}存在未关联实体: {missing[:5]}"
    relationship_ids = [record["relationship_id"] for record in relationships]
    assert len(relationship_ids) == len(set(relationship_ids)), "人物关系 ID 重复"
    for role, records, id_field in (
        ("武器—战技", weapon_skill_bindings, "relation_id"),
        ("战技参考值", skill_reference_values, "reference_id"),
        ("生物—掉落物", creature_drop_relations, "relation_id"),
    ):
        record_ids = [record[id_field] for record in records]
        assert len(record_ids) == len(set(record_ids)), f"{role}关系 ID 重复"
    for record in weapon_skill_bindings:
        assert record["weapon_entity_id"] in set(entity_ids), "武器—战技武器端点不存在"
        assert record["skill_entity_id"] in set(entity_ids), "武器—战技战技端点不存在"
    for record in skill_reference_values:
        assert record["skill_entity_id"] in set(entity_ids), "战技参考值战技端点不存在"
        if record.get("weapon_entity_id"):
            assert record["weapon_entity_id"] in set(entity_ids), "战技参考值武器端点不存在"
    for record in creature_drop_relations:
        assert record["creature_entity_id"] in set(entity_ids), "掉落关系生物端点不存在"
        assert record["item_entity_id"] in set(entity_ids), "掉落关系物品端点不存在"
        assert record["relation"] == "may_drop", "掉落关系类型非法"
        assert record.get("npc_param_ids") and record.get("item_lot_ids"), "掉落关系缺少参数来源"
        assert not ({"drop_rate", "drop_weight", "probability"} & set(record)), "掉落关系泄露概率数据"
    required_relationship_categories = {
        "identity", "kinship", "spouse", "allegiance", "mentorship",
        "hostility", "quest", "key_event",
    }
    assert required_relationship_categories <= {
        record["relationship_category"] for record in relationships
    }, "人物关系类型覆盖不完整"
    for record in relationships:
        assert record["source_entity_id"] in set(entity_ids), "人物关系起点不存在"
        assert record["target_entity_id"] in set(entity_ids), "人物关系终点不存在"
        assert record["directionality"] in {"directed", "symmetric"}, "人物关系方向性非法"
        assert record["assertion_type"] in {"direct_fact", "plot_inference"}, "人物关系事实类型非法"
        assert 0 <= record["confidence"] <= 1, "人物关系确定程度非法"
        assert record.get("evidence") and record.get("source_refs"), "人物关系缺少原文或来源"
        if record["assertion_type"] == "plot_inference":
            assert record.get("inference_note"), "剧情推断缺少推断说明"
        for evidence in record["evidence"]:
            document = phase1_documents.get(evidence["document_id"])
            assert document, "人物关系引用文档不存在"
            assert evidence["quote"] in (document.get("text") or ""), "人物关系引文与原文不符"
            assert evidence.get("source_ref"), "人物关系证据缺少来源"
    for record in stats:
        assert record["context"] in CONTEXTS, "数值 context 非法"
        assert record.get("game_version"), "数值缺少游戏版本"
    for record in acquisitions:
        assert record.get("source_refs"), "获取位置缺少来源"
        assert "sweep-granted" not in (record.get("location") or ""), "位置混入随机化提示"
        assert record["acquisition_type"] in {
            "pickup", "chest", "merchant", "enemy_drop", "boss_reward",
            "remembrance_exchange", "quest_reward", "crafting",
            "starting_equipment", "unknown",
        }, "获取方式非法"
        assert record.get("local_param_row_id"), "获取位置缺少本地 Param 行"
        for source in record["source_refs"]:
            assert source.get("revision"), "获取位置来源缺少版本"
            assert source.get("captured_at"), "获取位置来源缺少采集日期"
            assert source.get("license"), "获取位置来源缺少许可证"
            assert source.get("usage_restrictions"), "获取位置来源缺少使用限制"
    acquisition_ids = [record["acquisition_id"] for record in acquisitions]
    assert len(acquisition_ids) == len(set(acquisition_ids)), "获取记录 ID 重复"
    for record in reviews:
        assert record["context"] in CONTEXTS, "评价 context 非法"
        assert record.get("source_url") or record.get("source"), "攻略评价缺少可核查来源"
    assert all(record["context"] != "pvp" for record in pve_visible(stats)), "默认 PvE 过滤混入 PvP"

    by_name = {record["name_zh"]: record for record in entities if record.get("name_zh")}
    assert by_name["火焰啊，赐予我力量！"]["entity_type"] == "incantation"
    assert by_name["火焰壶"]["entity_type"] == "consumable"
    assert by_name["夜与火之剑"]["entity_type"] == "weapon"
    tag_index = {(tag["entity_id"], tag["relation"], tag["subtype"]): tag for tag in tags}
    flame_strength = by_name["火焰啊，赐予我力量！"]["entity_id"]
    fire_pot = by_name["火焰壶"]["entity_id"]
    night_fire = by_name["夜与火之剑"]["entity_id"]
    assert (flame_strength, "fire_buff", "fire") in tag_index
    assert (fire_pot, "fire_throwable", "fire") in tag_index
    assert (night_fire, "actual_fire_damage", "fire") in tag_index
    assert any(tag["subtype"] == "black_flame" and tag["include_in_build"] for tag in tags)
    assert any(tag["subtype"] == "frenzied_flame" and tag["include_in_build"] for tag in tags)
    assert any(tag["subtype"] == "magma" and tag["include_in_build"] for tag in tags)
    assert any(tag["relation"] == "fire_defense" and not tag["include_in_build"] for tag in tags)
    assert all(tag["basis"] in {"structured_mechanism", "game_text", "manual_annotation"} for tag in tags)
    assert all(tag.get("evidence") and tag.get("source_refs") for tag in tags)
    assert any(tag["relation"] == "lore_or_appearance_only" and not tag["include_in_build"] for tag in tags)

    entity_by_id = {record["entity_id"]: record for record in entities}
    assert entity_by_id["er:npc:110600"]["entity_type"] == "character"
    assert "菈妮" in entity_by_id["er:npc:110600"]["aliases"]
    assert entity_by_id["er:npc:904730000"]["entity_type"] == "boss"
    assert entity_by_id["er:npc:160700"]["entity_type"] == "character"
    assert entity_by_id["er:identity:miquella"]["game_id"] is None
    assert entity_by_id["er:identity:godwyn"]["game_id"] is None

    store = KnowledgeStore()
    fire_result = store.search("火焰", limit=20)
    ranni_result = store.search("菈妮", limit=20)
    black_knife_result = store.search("黑刀", limit=20)
    marika_result = store.search("玛莉卡", limit=20)
    miquella_result = store.search("米凯拉", limit=20)
    godwyn_result = store.search("葛德文", limit=20)
    assert fire_result["groups"]["物品"], "火焰验收没有物品结果"
    assert all(item["source_refs"] and item["original_excerpts"] for item in fire_result["groups"]["物品"])
    ranni = next(item for item in ranni_result["groups"]["人物"] if item["entity_id"] == "er:npc:110600")
    assert any(item["evidence_type"] == "npc_dialogue" for item in ranni["text_evidence"]), "菈妮缺少 NPC 对话证据"
    assert ranni["display_excerpt"] != ranni["name_zh"], "展示摘要仍退化为实体名称"
    assert marika_result["groups"]["人物"], "玛莉卡没有人物结果"
    assert any(item["entity_id"] == "er:identity:miquella" for item in miquella_result["groups"]["人物"]), "米凯拉没有身份记录"
    assert any(item["entity_id"] == "er:identity:godwyn" for item in godwyn_result["groups"]["人物"]), "葛德文没有身份记录"
    radahn_ids = {
        item["entity_id"] for item in ranni_result["groups"]["生物"]
        if item.get("identity_id") == "er:identity:radahn"
    }
    assert "er:npc:905220000" not in radahn_ids
    assert "er:npc:905220001" not in radahn_ids, "共享身份别名把本体文本串联到 DLC 拉塔恩形态"
    assassins = next(item for item in black_knife_result["groups"]["生物"] if item["name_zh"] == "黑刀刺客")
    assert assassins["variant_count"] >= 2, "黑刀刺客同名实体未折叠"
    assert any(
        evidence["evidence_type"] == "world_text"
        for records in black_knife_result["groups"].values()
        for record in records
        for evidence in record["text_evidence"]
    ), "黑刀查询缺少世界文本证据"

    before = digest_outputs()
    subprocess.run([sys.executable, str(Path(__file__).with_name("build_p0_knowledge.py"))], check=True,
                   stdout=subprocess.DEVNULL)
    after = digest_outputs()
    assert before == after, "P0 生成结果不可重复"
    print(json.dumps({
        "valid": True,
        "entities": len(entities),
        "stats": len(stats),
        "acquisitions": len(acquisitions),
        "entities_with_acquisitions": len({record["entity_id"] for record in acquisitions}),
        "reviews": len(reviews),
        "theme_tags": len(tags),
        "character_relationships": len(relationships),
        "weapon_skill_bindings": len(weapon_skill_bindings),
        "skill_reference_values": len(skill_reference_values),
        "creature_drop_relations": len(creature_drop_relations),
        "relationship_categories": sorted({record["relationship_category"] for record in relationships}),
        "relationship_assertions": sorted({record["assertion_type"] for record in relationships}),
        "unlinked_records": 0,
        "deterministic": True,
        "pve_contexts": sorted({record["context"] for record in pve_visible(stats)}),
        "acceptance_queries": ["火焰", "菈妮", "黑刀", "玛莉卡", "米凯拉", "葛德文"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

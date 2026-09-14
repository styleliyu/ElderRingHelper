from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, NamedTuple


ROOT = Path(__file__).resolve().parents[1]
P0 = ROOT / "data" / "p0"
PHASE1_DOCUMENTS = ROOT / "data" / "normalized" / "documents.jsonl"
TEXT_EVIDENCE_SUBCATEGORIES = {
    "NPC对话", "DLC NPC对话", "世界交互", "DLC世界交互",
    "地图交互", "DLC地图交互", "过场字幕",
}

GROUP_ORDER = ("人物", "职业", "物品", "生物", "地点")
ENTITY_GROUPS = {
    "character": "人物",
    "starting_class": "职业",
    "creature": "生物",
    "boss": "生物",
    "weapon": "物品",
    "armor": "物品",
    "shield": "物品",
    "talisman": "物品",
    "sorcery": "物品",
    "incantation": "物品",
    "ash_of_war": "物品",
    "spirit_ash": "物品",
    "consumable": "物品",
    "material": "物品",
    "item": "物品",
    "location": "地点",
}
TYPE_LABELS = {
    "character": "人物",
    "starting_class": "初始职业",
    "creature": "生物",
    "boss": "Boss",
    "weapon": "武器",
    "armor": "防具",
    "shield": "盾牌",
    "talisman": "护符",
    "sorcery": "魔法",
    "incantation": "祷告",
    "ash_of_war": "战灰",
    "spirit_ash": "骨灰",
    "consumable": "消耗品",
    "material": "材料",
    "item": "普通物品",
    "location": "地点",
}

# These are query expansions, not entity identity mappings. Stable entity joins still use game IDs.
CONCEPT_ALIASES = (
    ("黑焰", "black flame", "black_flame"),
    ("癫火", "frenzied flame", "frenzied_flame"),
    ("熔岩", "magma", "lava"),
    ("火焰", "火属性", "fire", "flame"),
    ("出血", "bleed", "hemorrhage"),
    ("冻伤", "frost", "frostbite"),
    ("中毒", "poison"),
    ("猩红腐败", "腐败", "scarlet rot", "rot"),
    ("雷电", "雷属性", "lightning", "thunder"),
    ("魔力", "魔法伤害", "magic"),
    ("神圣", "圣属性", "holy"),
    ("物理", "physical"),
    ("力量", "strength"),
    ("敏捷", "dexterity"),
    ("智力", "intelligence"),
    ("信仰", "faith"),
    ("感应", "arcane"),
    ("祷告", "incantation"),
    ("魔法", "sorcery"),
    ("战灰", "ash of war", "ash_of_war"),
    ("骨灰", "spirit ash", "spirit_ash"),
    ("护符", "talisman"),
    ("武器", "weapon"),
    ("盾牌", "shield"),
    ("防具", "armor"),
)

RELATION_LABELS = {
    "actual_fire_damage": "造成火属性伤害",
    "fire_ability": "具有火焰能力",
    "fire_boosting_equipment": "强化火焰能力",
    "fire_buff": "火焰增益",
    "fire_defense": "火属性防御",
    "fire_spell": "火焰法术",
    "fire_throwable": "火焰投掷道具",
    "flame_skill": "火焰战技",
    "lore_or_appearance_only": "仅背景或外观涉及火焰",
}
SUBTYPE_LABELS = {
    "fire": "火焰",
    "black_flame": "黑焰",
    "frenzied_flame": "癫火",
    "magma": "熔岩",
}
ACQUISITION_LABELS = {
    "pickup": "拾取",
    "chest": "宝箱",
    "merchant": "商人购买",
    "enemy_drop": "敌人掉落",
    "boss_reward": "Boss奖励",
    "remembrance_exchange": "追忆兑换",
    "quest_reward": "任务奖励",
    "crafting": "制作",
    "starting_equipment": "初始装备",
    "unknown": "未知获取方式",
}
ATTRIBUTE_LABELS = {
    "level": "等级",
    "vigor": "生命力",
    "mind": "集中力",
    "endurance": "耐力",
    "strength": "力量",
    "dexterity": "灵巧",
    "intelligence": "智力",
    "faith": "信仰",
    "arcane": "感应",
}

# Archipelago uses compact region buckets. Expanding them only improves keyword matching;
# the acquisition record remains unchanged and traceable to its original source.
REGION_ALIASES = {
    "Abyssal": "Abyssal Woods",
    "Altus": "Altus Plateau",
    "Ancient Ruins": "Ancient Ruins of Rauh",
    "Ashen Capital": "Leyndell, Ashen Capital",
    "Belurat": "Belurat, Tower Settlement",
    "Cerulean": "Cerulean Coast",
    "Enir Ilim": "Enir-Ilim",
    "Ensis": "Castle Ensis",
    "Farum Azula": "Crumbling Farum Azula",
    "Gravesite": "Gravesite Plain",
    "Haligtree": "Miquella's Haligtree",
    "Leyndell": "Leyndell, Royal Capital",
    "Liurnia": "Liurnia of the Lakes",
    "Mohgwyn": "Mohgwyn Palace",
    "Stormveil": "Stormveil Castle",
    "Weeping": "Weeping Peninsula",
    "Raya Lucaria Academy": "Academy of Raya Lucaria",
}

PUNCTUATION_RE = re.compile(r"[^0-9a-z\u3400-\u9fff]+")
ASCII_TERM_RE = re.compile(r"[0-9a-z ]+")
BUILD_SUFFIX_RE = re.compile(r"(?:流派|构筑|流|build)$", re.IGNORECASE)
PLACEHOLDER_NAME_RE = re.compile(r"^\s*(?:\[ERROR\].*|%null%|(?:DLC\s+)?dummy)\s*$", re.IGNORECASE)


def normalize(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return " ".join(PUNCTUATION_RE.sub(" ", text).split())


def normalized_contains(value: str, term: str) -> bool:
    """Use token boundaries for Latin labels while retaining Chinese substring search."""
    if not value or not term:
        return False
    if ASCII_TERM_RE.fullmatch(term):
        return bool(re.search(rf"(?:^| ){re.escape(term)}(?:$| )", value))
    return term in value


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"缺少 P0 数据文件：{path}")
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def is_placeholder_entity(entity: dict[str, Any]) -> bool:
    return any(
        PLACEHOLDER_NAME_RE.fullmatch(str(entity.get(field) or ""))
        for field in ("name_zh", "name_en")
    )


def source_key(source: dict[str, Any]) -> str:
    return json.dumps(source, ensure_ascii=False, sort_keys=True)


def deduplicate_dicts(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        key = source_key(record)
        if key not in seen:
            seen.add(key)
            result.append(record)
    return result


def document_source_ref(document: dict[str, Any]) -> dict[str, Any]:
    source = document.get("source") or {}
    return {
        "source_id": source.get("dataset") or "phase1_document",
        "kind": "fact",
        "path": source.get("file"),
        "record_id": document.get("id"),
        "table": source.get("table"),
        "revision": source.get("revision"),
        "license": source.get("license"),
        "url": source.get("url") or source.get("repository_url"),
    }


def expanded_query_terms(query: str) -> list[str]:
    original = normalize(query)
    if not original:
        return []
    terms = {original}
    stripped = normalize(BUILD_SUFFIX_RE.sub("", query.strip()))
    if stripped:
        terms.add(stripped)
    alias_groups = [
        {normalize(alias) for alias in aliases}
        for aliases in CONCEPT_ALIASES
    ]

    def appears(alias: str) -> bool:
        if any("\u3400" <= character <= "\u9fff" for character in alias):
            return alias in original
        if " " in alias:
            return alias in original
        return alias in original.split()

    matched_groups = [
        aliases for aliases in alias_groups
        if any(alias and appears(alias) for alias in aliases)
    ]
    specific_fire_terms = {
        normalize(value)
        for value in ("黑焰", "black flame", "black_flame", "癫火", "frenzied flame", "frenzied_flame", "熔岩", "magma", "lava")
    }
    has_specific_fire = any(appears(alias) for alias in specific_fire_terms)
    for aliases in matched_groups:
        if has_specific_fire and aliases == {"火焰", "火属性", "fire", "flame"}:
            continue
        terms.update(aliases)
    return sorted(terms, key=lambda term: (-len(term), term))


def excerpt(value: str, term: str, limit: int = 90) -> str:
    compact = " ".join(str(value).split())
    normalized = normalize(compact)
    position = normalized.find(term)
    if position < 0 or len(compact) <= limit:
        return compact[:limit]
    # Normalization can shift positions slightly; this is display-only evidence.
    start = max(0, position - limit // 3)
    end = min(len(compact), start + limit)
    return ("…" if start else "") + compact[start:end] + ("…" if end < len(compact) else "")


class SearchField(NamedTuple):
    name: str
    value: str
    weight: int


class KnowledgeStore:
    def __init__(self, data_dir: Path = P0, documents_path: Path | None = PHASE1_DOCUMENTS) -> None:
        self.data_dir = data_dir
        self.entities = [
            entity for entity in load_jsonl(data_dir / "entities.jsonl")
            if not is_placeholder_entity(entity)
        ]
        self.entities.extend(self._load_starting_classes(documents_path))
        self.stats = self._group(
            record
            for record in load_jsonl(data_dir / "pve_stats.jsonl")
            if record.get("context") in {"shared", "pve"}
        )
        self.acquisitions = self._group(load_jsonl(data_dir / "acquisitions.jsonl"))
        self.tags = self._group(load_jsonl(data_dir / "theme_tags.jsonl"))
        self.place_names = self._place_name_index()
        self.text_evidence = self._load_text_evidence(documents_path)

    @staticmethod
    def _load_starting_classes(path: Path | None) -> list[dict[str, Any]]:
        if path is None or not path.exists():
            return []
        result = []
        for document in load_jsonl(path):
            if document.get("category") != "职业" or document.get("subcategory") != "初始职业":
                continue
            parts = [part.strip() for part in re.split(r"\n\s*\n", document.get("text") or "") if part.strip()]
            english_name = parts[1] if len(parts) > 1 else None
            result.append({
                "entity_id": f"document:{document['id']}",
                "entity_type": "starting_class",
                "subcategory": "starting_class",
                "name_zh": document.get("title"),
                "name_en": english_name,
                "aliases": [],
                "is_dlc": False,
                "description": document.get("text"),
                "starting_stats": document.get("metadata", {}).get("stats"),
                "source_document_id": document["id"],
                "source_refs": [document_source_ref(document)],
            })
        return result

    @staticmethod
    def _load_text_evidence(path: Path | None) -> list[dict[str, Any]]:
        if path is None or not path.exists():
            return []
        result = []
        for document in load_jsonl(path):
            if document.get("subcategory") not in TEXT_EVIDENCE_SUBCATEGORIES:
                continue
            searchable = " ".join(filter(None, (document.get("title"), document.get("text"))))
            if not normalize(searchable):
                continue
            result.append({
                "document": document,
                "normalized_text": normalize(searchable),
            })
        return result

    @staticmethod
    def _group(records: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            grouped[record["entity_id"]].append(record)
        return dict(grouped)

    def _place_name_index(self) -> dict[str, set[str]]:
        result: dict[str, set[str]] = defaultdict(set)
        for entity in self.entities:
            if entity.get("entity_type") != "location":
                continue
            english = normalize(entity.get("name_en"))
            if not english:
                continue
            for value in (entity.get("name_zh"), entity.get("name_en"), *entity.get("aliases", [])):
                if value:
                    result[english].add(str(value))
        return dict(result)

    def _region_search_values(self, region: str | None) -> list[str]:
        if not region:
            return []
        expanded = REGION_ALIASES.get(region, region)
        values = {region, expanded}
        values.update(self.place_names.get(normalize(expanded), set()))
        return sorted(values)

    def _fields(self, entity: dict[str, Any]) -> list[SearchField]:
        entity_id = entity["entity_id"]
        fields = [
            SearchField("entity_id", entity_id, 120),
            SearchField("中文名称", entity.get("name_zh") or "", 100),
            SearchField("英文名称", entity.get("name_en") or "", 95),
            SearchField("实体类型", f"{entity['entity_type']} {TYPE_LABELS.get(entity['entity_type'], '')}", 35),
            SearchField("子分类", entity.get("subcategory") or "", 30),
            SearchField("描述", entity.get("description") or "", 18),
        ]
        fields.extend(SearchField("别名", alias, 90) for alias in entity.get("aliases", []))
        if entity_type := entity.get("entity_type"):
            if entity_type == "starting_class" and entity.get("starting_stats"):
                fields.append(SearchField(
                    "初始属性",
                    json.dumps(entity["starting_stats"], ensure_ascii=False, sort_keys=True),
                    24,
                ))

        for tag in self.tags.get(entity_id, []):
            tag_text = " ".join(
                filter(
                    None,
                    (
                        tag.get("theme"),
                        tag.get("subtype"),
                        SUBTYPE_LABELS.get(tag.get("subtype")),
                        tag.get("relation"),
                        RELATION_LABELS.get(tag.get("relation")),
                        tag.get("evidence"),
                    ),
                )
            )
            weight = 55 if tag.get("include_in_build") else 16
            fields.append(SearchField("主题标签", tag_text, weight))

        for record in self.stats.get(entity_id, []):
            stats_text = json.dumps(
                {
                    key: record.get(key)
                    for key in (
                        "damage_types", "requirements", "scaling", "weight", "fp_cost",
                        "stamina_cost", "status_buildup", "affinity",
                    )
                    if record.get(key) is not None
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            fields.append(SearchField("PvE数值", stats_text, 24))

        for record in self.acquisitions.get(entity_id, []):
            region_values = self._region_search_values(record.get("region"))
            location_text = " ".join(
                filter(
                    None,
                    (
                        *region_values,
                        record.get("location"),
                        record.get("acquisition_type"),
                        ACQUISITION_LABELS.get(record.get("acquisition_type")),
                    ),
                )
            )
            fields.append(SearchField("获取位置", location_text, 22))
        return fields

    @staticmethod
    def _field_score(field: SearchField, term: str) -> int:
        value = normalize(field.value)
        if not normalized_contains(value, term):
            return 0
        if value == term:
            return field.weight + 35
        if value.startswith(term):
            return field.weight + 15
        return field.weight

    def _matching_documents(self, terms: list[str]) -> list[dict[str, Any]]:
        return [
            item for item in self.text_evidence
            if any(normalized_contains(item["normalized_text"], term) for term in terms)
        ]

    @staticmethod
    def _document_evidence(
        entity: dict[str, Any],
        matching_documents: list[dict[str, Any]],
        terms: list[str],
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        labels = sorted({
            normalize(value)
            for value in (
                entity.get("name_zh"), entity.get("name_en"),
                *entity.get("evidence_aliases", entity.get("aliases", [])),
            )
            if len(normalize(value)) >= 2
        }, key=lambda value: (-len(value), value))
        if not labels:
            return []
        candidates = []
        for item in matching_documents:
            document = item["document"]
            normalized_text = item["normalized_text"]
            matched_label = next(
                (label for label in labels if normalized_contains(normalized_text, label)),
                None,
            )
            if matched_label is None:
                continue
            best_term = next(
                (term for term in terms if normalized_contains(normalized_text, term)),
                terms[0],
            )
            entity_name = entity.get("name_zh") or entity.get("name_en") or entity["entity_id"]
            subcategory = document.get("subcategory") or ""
            candidates.append({
                "document_id": document.get("id"),
                "evidence_type": "npc_dialogue" if "NPC对话" in subcategory else "world_text",
                "relation": "text_mention",
                "subcategory": subcategory,
                "title": document.get("title"),
                "original_excerpt": excerpt(document.get("text") or "", best_term, limit=160),
                "matched_query_term": best_term,
                "matched_entity_label": matched_label,
                "relation_reason": (
                    f"原文直接提到“{best_term}”"
                    if matched_label == best_term
                    else f"原文同时提到查询词“{best_term}”和实体“{entity_name}”"
                ),
                "source_refs": [document_source_ref(document)],
            })
        selected: list[dict[str, Any]] = []
        for evidence_type in ("npc_dialogue", "world_text"):
            representative = next(
                (item for item in candidates if item["evidence_type"] == evidence_type),
                None,
            )
            if representative is not None:
                selected.append(representative)
        for item in candidates:
            if item not in selected:
                selected.append(item)
            if len(selected) >= limit:
                break
        return selected[:limit]

    def _result_sources(
        self,
        entity: dict[str, Any],
        evidence: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        entity_id = entity["entity_id"]
        sources: list[dict[str, Any]] = list(entity.get("source_refs", []))
        for records in (self.stats.get(entity_id, []), self.acquisitions.get(entity_id, []), self.tags.get(entity_id, [])):
            for record in records:
                sources.extend(record.get("source_refs", []))
        for record in evidence:
            sources.extend(record.get("source_refs", []))
        return deduplicate_dicts(sources)

    @staticmethod
    def _original_excerpts(
        entity: dict[str, Any], evidence: list[dict[str, Any]], terms: list[str]
    ) -> list[dict[str, Any]]:
        refs = entity.get("source_refs", [])
        text = entity.get("description") or entity.get("name_zh") or entity.get("name_en") or ""
        normalized_text = normalize(text)
        best_term = next(
            (term for term in terms if normalized_contains(normalized_text, term)),
            terms[0],
        )
        result = [{
            "kind": item["evidence_type"],
            "text": item["original_excerpt"],
            "source_refs": item["source_refs"],
        } for item in evidence]
        result.append({
            "kind": "game_description" if entity.get("description") else "game_name",
            "text": excerpt(text, best_term, limit=180),
            "source_refs": refs,
        })
        return result

    @staticmethod
    def _collapse_results(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            display_name = normalize(record.get("name_zh") or record.get("name_en") or record["entity_id"])
            buckets[(record["entity_type"], display_name)].append(record)

        collapsed: list[dict[str, Any]] = []
        for variants in buckets.values():
            variants.sort(key=lambda item: (-item["score"], item["entity_id"]))
            primary = dict(variants[0])
            primary["variant_count"] = len(variants)
            primary["variant_entity_ids"] = [item["entity_id"] for item in variants]
            primary["variants"] = [
                {
                    "entity_id": item["entity_id"],
                    "game_id": item.get("game_id"),
                    "name_zh": item.get("name_zh"),
                    "name_en": item.get("name_en"),
                    "is_dlc": item.get("is_dlc", False),
                }
                for item in variants
            ]
            dlc_flags = [bool(item.get("is_dlc", False)) for item in variants]
            primary["is_dlc"] = all(dlc_flags)
            primary["has_dlc_variants"] = any(dlc_flags)
            primary["content_scope"] = (
                "dlc" if all(dlc_flags) else "mixed" if any(dlc_flags) else "base_game"
            )
            primary["matched_fields"] = sorted({field for item in variants for field in item["matched_fields"]})
            primary["match_evidence"] = deduplicate_dicts(
                match for item in variants for match in item["match_evidence"]
            )[:5]
            primary["text_evidence"] = deduplicate_dicts(
                evidence for item in variants for evidence in item["text_evidence"]
            )[:5]
            primary["original_excerpts"] = deduplicate_dicts(
                original for item in variants for original in item["original_excerpts"]
            )[:5]
            primary["relation_reasons"] = list(dict.fromkeys(
                evidence["relation_reason"]
                for evidence in primary["text_evidence"]
                if evidence.get("relation_reason")
            ))
            primary["display_excerpt"] = (
                primary["text_evidence"][0]["original_excerpt"]
                if primary["text_evidence"]
                else primary["original_excerpts"][0]["text"]
                if primary["original_excerpts"] else None
            )
            primary["source_refs"] = deduplicate_dicts(
                source for item in variants for source in item["source_refs"]
            )
            primary["theme_tags"] = deduplicate_dicts(
                tag for item in variants for tag in item["theme_tags"]
            )
            primary["pve_stats"] = deduplicate_dicts(
                stat for item in variants for stat in item["pve_stats"]
            )
            primary["acquisition_count"] = sum(item["acquisition_count"] for item in variants)
            primary["acquisitions"] = deduplicate_dicts(
                acquisition for item in variants for acquisition in item["acquisitions"]
            )[:3]
            collapsed.append(primary)
        return collapsed

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        entity_types: set[str] | None = None,
    ) -> dict[str, Any]:
        if limit < 1:
            raise ValueError("limit 必须大于 0")
        terms = expanded_query_terms(query)
        if not terms:
            raise ValueError("查询关键词不能为空")

        grouped_results: dict[str, list[dict[str, Any]]] = {group: [] for group in GROUP_ORDER}
        raw_matches: dict[str, int] = {group: 0 for group in GROUP_ORDER}
        matching_documents = self._matching_documents(terms)
        for entity in self.entities:
            entity_type = entity["entity_type"]
            if entity_types and entity_type not in entity_types:
                continue
            group = ENTITY_GROUPS.get(entity_type)
            if group is None:
                continue
            best_by_field: dict[str, tuple[int, dict[str, str]]] = {}
            for field in self._fields(entity):
                best_term = ""
                best_score = 0
                for term in terms:
                    candidate = self._field_score(field, term)
                    if candidate > best_score:
                        best_score = candidate
                        best_term = term
                if best_score:
                    match = {
                        "field": field.name,
                        "term": best_term,
                        "evidence": excerpt(field.value, best_term),
                    }
                    previous = best_by_field.get(field.name)
                    if previous is None or best_score > previous[0]:
                        best_by_field[field.name] = (best_score, match)
            text_evidence = self._document_evidence(entity, matching_documents, terms)
            if text_evidence:
                best_by_field["文本证据"] = (14, {
                    "field": "文本证据",
                    "term": next((
                        term for term in terms
                        if normalized_contains(normalize(text_evidence[0]["original_excerpt"]), term)
                    ), terms[0]),
                    "evidence": text_evidence[0]["original_excerpt"],
                })
            score = sum(item[0] for item in best_by_field.values())
            matches = [item[1] for item in best_by_field.values()]
            if not score:
                continue
            tags = self.tags.get(entity["entity_id"], [])
            if matches and all(
                tag.get("relation") == "lore_or_appearance_only"
                for tag in tags
                if any(match["field"] == "主题标签" for match in matches)
            ) and any(match["field"] == "主题标签" for match in matches):
                score = max(1, score - 8)

            acquisitions = self.acquisitions.get(entity["entity_id"], [])
            result = {
                "entity_id": entity["entity_id"],
                "game_id": entity.get("game_id"),
                "entity_type": entity_type,
                "type_label": TYPE_LABELS.get(entity_type, entity_type),
                "name_zh": entity.get("name_zh"),
                "name_en": entity.get("name_en"),
                "identity_id": entity.get("identity_id"),
                "form_id": entity.get("form_id"),
                "is_dlc": entity.get("is_dlc", False),
                "score": score,
                "matched_fields": sorted({match["field"] for match in matches}),
                "match_evidence": matches[:5],
                "text_evidence": text_evidence,
                "original_excerpts": self._original_excerpts(entity, text_evidence, terms),
                "source_refs": self._result_sources(entity, text_evidence),
                "theme_tags": [
                    {
                        key: tag.get(key)
                        for key in ("theme", "subtype", "relation", "include_in_build", "basis", "evidence", "source_refs")
                    }
                    for tag in tags
                ],
                "pve_stats": self.stats.get(entity["entity_id"], []),
                "starting_stats": entity.get("starting_stats"),
                "acquisition_count": len(acquisitions),
                "acquisitions": [
                    {
                        key: record.get(key)
                        for key in ("region", "location", "acquisition_type", "verification_status", "source_refs")
                    }
                    for record in acquisitions[:3]
                ],
            }
            raw_matches[group] += 1
            grouped_results[group].append(result)

        total_matches: dict[str, int] = {}
        for group in GROUP_ORDER:
            grouped_results[group] = self._collapse_results(grouped_results[group])
            total_matches[group] = len(grouped_results[group])
            grouped_results[group].sort(
                key=lambda item: (
                    -item["score"],
                    normalize(item.get("name_zh") or item.get("name_en")),
                    item["entity_id"],
                )
            )
            grouped_results[group] = grouped_results[group][:limit]

        return {
            "query": query,
            "expanded_terms": terms,
            "limit_per_group": limit,
            "total_matches": total_matches,
            "raw_matches": raw_matches,
            "groups": grouped_results,
        }


def parse_entity_types(value: str | None) -> set[str] | None:
    if not value:
        return None
    reverse_labels = {label: entity_type for entity_type, label in TYPE_LABELS.items()}
    reverse_groups = {
        "人物": {"character"},
        "职业": {"starting_class"},
        "生物": {"creature", "boss"},
        "地点": {"location"},
        "物品": {key for key, group in ENTITY_GROUPS.items() if group == "物品"},
    }
    result: set[str] = set()
    unknown: list[str] = []
    for raw in value.split(","):
        item = raw.strip()
        if not item:
            continue
        if item in reverse_groups:
            result.update(reverse_groups[item])
        elif item in ENTITY_GROUPS:
            result.add(item)
        elif item in reverse_labels:
            result.add(reverse_labels[item])
        else:
            unknown.append(item)
    if unknown:
        raise ValueError(f"未知实体类型：{', '.join(unknown)}")
    return result or None


def print_text(result: dict[str, Any]) -> None:
    print(f"查询：{result['query']}")
    print(f"扩展词：{', '.join(result['expanded_terms'])}")
    for group in GROUP_ORDER:
        records = result["groups"][group]
        total = result["total_matches"][group]
        print(f"\n[{group}] {total} 条匹配，显示 {len(records)} 条")
        if not records:
            print("  （无）")
            continue
        for index, record in enumerate(records, 1):
            name = record.get("name_zh") or record.get("name_en") or record["entity_id"]
            english = f" / {record['name_en']}" if record.get("name_en") else ""
            dlc = " [DLC]" if record.get("is_dlc") else ""
            fields = "、".join(record["matched_fields"])
            variants = f"，折叠 {record['variant_count']} 个稳定ID" if record.get("variant_count", 1) > 1 else ""
            print(f"  {index}. {name}{english}{dlc}（{record['type_label']}，分数 {record['score']}{variants}）")
            print(f"     命中：{fields}")
            if record.get("starting_stats"):
                stats = "、".join(
                    f"{ATTRIBUTE_LABELS[key]} {record['starting_stats'][key]}"
                    for key in ATTRIBUTE_LABELS
                    if key in record["starting_stats"]
                )
                print(f"     初始属性：{stats}")
            if record["acquisitions"]:
                sample = record["acquisitions"][0]
                print(f"     获取：{sample.get('location') or sample.get('region')}")
            if record.get("relation_reasons"):
                print(f"     关联：{record['relation_reasons'][0]}")
            if record.get("display_excerpt"):
                print(f"     原文：{record['display_excerpt']}")
            if record.get("source_refs"):
                source_ids = sorted({source.get("source_id", "unknown") for source in record["source_refs"]})
                print(f"     来源：{', '.join(source_ids)}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="按关键词检索 P0 艾尔登法环实体，并按大类列出结果。")
    parser.add_argument("query", help="中文或英文关键词，例如：火焰流、black flame、宁姆格福")
    parser.add_argument("--limit", type=int, default=10, help="每个大类最多显示多少条，默认 10")
    parser.add_argument("--type", dest="entity_types", help="按大类或实体类型过滤，多个值用逗号分隔")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--data-dir", type=Path, default=P0, help="P0 数据目录")
    parser.add_argument("--documents", type=Path, default=PHASE1_DOCUMENTS, help="第一阶段文档，用于补充初始职业、NPC对话与世界文本证据")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        entity_types = parse_entity_types(args.entity_types)
        result = KnowledgeStore(args.data_dir, args.documents).search(
            args.query,
            limit=args.limit,
            entity_types=entity_types,
        )
    except (FileNotFoundError, ValueError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_text(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

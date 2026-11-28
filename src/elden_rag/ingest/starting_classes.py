"""Deterministic builders for Vanilla (12) and Convergence (27) starting classes."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from pathlib import Path
import re
from typing import Any

from elden_rag.domain.entry_detail import (
    ClassArmorSetGroup,
    ClassGuideEntityRef,
    ClassGuideItem,
    DetailSourceRef,
    StartingClassData,
    StartingClassItemLink,
    StartingClassSection,
)
from elden_rag.domain.p0 import Entity, SourceRef, TextDocument
from elden_rag.ingest.convergence import TextRow, display_text, read_param, read_text_directory


VANILLA_CLASS_IDS: tuple[str, ...] = tuple(str(i) for i in range(3000, 3012))
CONVERGENCE_CLASS_IDS: tuple[str, ...] = (
    *(str(i) for i in range(3000, 3010)),
    *(str(i) for i in range(3012, 3029)),
)

VANILLA_CLASS_NAMES_EN: dict[str, str] = {
    "3000": "Vagabond",
    "3001": "Warrior",
    "3002": "Hero",
    "3003": "Bandit",
    "3004": "Astrologer",
    "3005": "Prophet",
    "3006": "Confessor",
    "3007": "Samurai",
    "3008": "Prisoner",
    "3009": "Wretch",
    "3010": "Ides Knight",
    "3011": "Heavy Knight",
}

_EQUIP_SLOTS: tuple[tuple[str, str, str, str, str | None], ...] = (
    ("equip_Wep_Right", "weapon", "right_hand", "右手武器", None),
    ("equip_Subwep_Right", "weapon", "right_hand_2", "右手副武器", None),
    ("equip_Wep_Left", "weapon", "left_hand", "左手装备", None),
    ("equip_Subwep_Left", "weapon", "left_hand_2", "左手副装备", None),
    ("equip_Helm", "protector", "helm", "头盔", None),
    ("equip_Armer", "protector", "chest", "铠甲", None),
    ("equip_Gaunt", "protector", "gauntlets", "臂甲", None),
    ("equip_Leg", "protector", "legs", "腿甲", None),
    ("equip_Arrow", "weapon", "ammo", "箭矢", "arrowNum"),
    ("equip_Bolt", "weapon", "ammo", "弩箭", "boltNum"),
)

_SKIP_COMMON_ITEM_IDS: frozenset[int] = frozenset({1001, 1051, 130})

_STAT_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("力气", "strength"),
    ("力量", "strength"),
    ("灵巧", "dexterity"),
    ("智力", "intelligence"),
    ("信仰", "faith"),
    ("感应", "arcane"),
)

_LINE_SPLIT_RE = re.compile(r"\s+[-–—]\s+")
_RUNE_HEADER_RE = re.compile(r"^以下地点可获得.+卢恩[：:]?$")
_ARMOR_HEADER_RE = re.compile(r"^.+值得注意的防具套装[：:]?$")
_WEAPON_HEADER_RE = re.compile(r"^.+值得注意的武器[：:]?$")


def _common_prefix(values: Sequence[str]) -> str:
    if len(values) < 2:
        return ""
    shortest = min(values, key=len)
    length = 0
    for idx, ch in enumerate(shortest):
        if all(value[idx] == ch for value in values):
            length = idx + 1
        else:
            break
    return shortest[:length]


def _extract_primary_stats(*texts: str | None) -> tuple[str, ...]:
    found: list[str] = []
    for raw in texts:
        if not raw:
            continue
        for line in raw.splitlines():
            if "专精" in line or "主要使用" in line:
                for keyword, stat_key in _STAT_KEYWORDS:
                    if keyword in line and stat_key not in found:
                        found.append(stat_key)
    return tuple(found)


def _extract_stats(values: Mapping[str, Any]) -> tuple[int, dict[str, int]]:
    level = int(values.get("soulLv") or 1)
    stats = {
        "vigor": int(values.get("baseVit") or 0),
        "mind": int(values.get("baseWil") or 0),
        "endurance": int(values.get("baseEnd") or 0),
        "strength": int(values.get("baseStr") or 0),
        "dexterity": int(values.get("baseDex") or 0),
        "intelligence": int(values.get("baseMag") or 0),
        "faith": int(values.get("baseFai") or 0),
        "arcane": int(values.get("baseLuc") or 0),
    }
    return level, stats


def _extract_starting_gear(
    values: Mapping[str, Any],
    entities_by_id: Mapping[str, Mapping[str, Any]],
    *,
    fallback_names: Mapping[tuple[str, str], str] | None = None,
) -> tuple[
    tuple[StartingClassItemLink, ...],
    tuple[StartingClassItemLink, ...],
    tuple[StartingClassItemLink, ...],
]:
    equipment: list[StartingClassItemLink] = []
    spells: list[StartingClassItemLink] = []
    items: list[StartingClassItemLink] = []

    def lookup(prefix: str, item_id: int) -> tuple[str | None, str | None]:
        eid = f"er:{prefix}:{item_id}"
        entity = entities_by_id.get(eid)
        if entity is not None:
            name = entity.get("name_zh") or entity.get("name_en")
            return (str(name), eid) if name else (None, None)
        if fallback_names:
            fmg_family = {"weapon": "WeaponName", "protector": "ProtectorName", "goods": "GoodsName"}.get(prefix)
            if fmg_family and (fmg_family, str(item_id)) in fallback_names:
                return fallback_names[(fmg_family, str(item_id))], None
        return None, None

    for field, prefix, slot, label, qty_field in _EQUIP_SLOTS:
        raw_id = values.get(field)
        if not isinstance(raw_id, int) or raw_id <= 0:
            continue
        name, eid = lookup(prefix, raw_id)
        if not name:
            continue
        qty = None
        if qty_field:
            raw_qty = values.get(qty_field)
            if isinstance(raw_qty, int) and raw_qty > 0:
                qty = raw_qty
        equipment.append(
            StartingClassItemLink(
                slot=slot,
                slot_label=label,
                name=name,
                entity_id=eid,
                quantity=qty,
            )
        )

    for index in range(1, 8):
        raw_id = values.get(f"equip_Spell_{index:02d}")
        if not isinstance(raw_id, int) or raw_id <= 0:
            continue
        name, eid = lookup("goods", raw_id)
        if not name:
            continue
        spells.append(
            StartingClassItemLink(
                slot=f"spell_{index}",
                slot_label="初始法术",
                name=name,
                entity_id=eid,
            )
        )

    seen_items: set[int] = set()
    for prefix_field, qty_prefix, count in (("item", "itemNum", 10), ("secondaryItem", "secondaryItemNum", 6)):
        for index in range(1, count + 1):
            raw_id = values.get(f"{prefix_field}_{index:02d}")
            if (
                not isinstance(raw_id, int)
                or raw_id <= 0
                or raw_id in _SKIP_COMMON_ITEM_IDS
                or 8800 <= raw_id <= 8899
                or raw_id in seen_items
            ):
                continue
            name, eid = lookup("goods", raw_id)
            if not name:
                continue
            seen_items.add(raw_id)
            raw_qty = values.get(f"{qty_prefix}_{index:02d}")
            qty = raw_qty if isinstance(raw_qty, int) and raw_qty > 1 else None
            items.append(
                StartingClassItemLink(
                    slot=f"item_{len(items) + 1}",
                    slot_label="携带道具",
                    name=name,
                    entity_id=eid,
                    quantity=qty,
                )
            )

    return tuple(equipment), tuple(spells), tuple(items)


def _norm_key(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


# Verified single-character translation typos between Convergence class notes and FMG item names.
_VERIFIED_NAME_TYPOS: dict[str, str] = {
    "凯丹腿甲": "凯丹长裤",   # Kaiden Trousers (er:protector:50300)
    "罗泽斯的斧": "罗泽司的斧",  # Rosus' Axe (er:weapon:14120000)
    "龙戟": "龙人戟",         # Dragonkin Halberd (er:weapon:18140000)
    "灭洛斯之剑": "灭洛斯剑",  # Sword of Milos (er:weapon:3160000)
}

# Verified Chinese armor set stem aliases when the note uses a different Chinese set title than piece names.
_VERIFIED_ARMOR_SET_STEMS: dict[str, str] = {
    "满月女王": "女王",     # Queen's Crescent Crown / Robe / Bracelets / Leggings (510000-510300)
    "幼年狮子": "年少狮子",  # Young Lion's Helm / Armor / Gauntlets / Greaves (5270000-5270300)
    "马雷家": "玛雷家",     # Marais Mask / Robe (963000-963100)
}


def _is_whole_armor_set_name(name: str) -> bool:
    return name.endswith("套装") or (
        name.endswith("套") and not name.endswith(("腕套", "手套", "指套", "护套"))
    )


def _armor_set_stem(name: str) -> str:
    for suffix in ("套装", "套"):
        if name.endswith(suffix):
            stem = name[: -len(suffix)].strip()
            return _VERIFIED_ARMOR_SET_STEMS.get(stem, stem)
    return name.strip()


def _armor_set_en_stem(name_en: str | None) -> str | None:
    if not name_en:
        return None
    cleaned = re.sub(r"\s+set$", "", name_en.strip(), flags=re.IGNORECASE).strip()
    return cleaned or None


def _split_compound_weapon_parts(name_zh: str) -> list[str]:
    if "/" in name_zh:
        parts = [p.strip() for p in name_zh.split("/") if p.strip()]
        if len(parts) == 2 and len(parts[1]) == 1 and len(parts[0]) >= 3:
            # e.g. "石像鬼大剑/戟" -> ["石像鬼大剑", "石像鬼戟"] (inherit shared stem before weapon noun)
            first = parts[0]
            for noun in ("大剑", "巨剑", "曲剑", "大斧", "双头剑", "战戟", "长枪"):
                if first.endswith(noun) and len(first) > len(noun):
                    return [first, first[: -len(noun)] + parts[1]]
            return [first, first[:-1] + parts[1]]
        return parts
    if "与" in name_zh:
        parts = [p.strip() for p in name_zh.split("与") if p.strip()]
        if len(parts) >= 2:
            return parts
    return []


class _GuideEntityResolver:
    def __init__(self, entities: Sequence[Mapping[str, Any]]) -> None:
        self.by_zh: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        self.by_en: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        self.armor_groups: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
        self.locations: list[tuple[str, str]] = []
        loc_map: dict[str, list[str]] = defaultdict(list)

        for entity in entities:
            if entity.get("identity_id") and not entity.get("identity_primary"):
                continue
            zh = entity.get("name_zh")
            en = entity.get("name_en")
            if zh:
                self.by_zh[_norm_key(str(zh))].append(entity)
                if entity.get("entity_type") == "location":
                    loc_map[str(zh).strip()].append(str(entity["entity_id"]))
            if en:
                self.by_en[_norm_key(str(en))].append(entity)
            if entity.get("entity_type") == "armor":
                zh_s = str(zh or "")
                en_s = str(en or "")
                if "（轻装）" in zh_s or "(Altered)" in en_s:
                    continue
                eid = str(entity["entity_id"])
                tail = eid.rsplit(":", 1)[-1]
                if tail.isdigit():
                    self.armor_groups[int(tail) // 10000].append(entity)
        for gid in self.armor_groups:
            self.armor_groups[gid].sort(key=lambda row: int(str(row["entity_id"]).rsplit(":", 1)[-1]))
        self.unique_locations: dict[str, str] = {
            name: ids[0] for name, ids in loc_map.items() if len(ids) == 1 and len(name) >= 2
        }
        self.sorted_location_names = sorted(
            (name for name in self.unique_locations if len(name) >= 3),
            key=len,
            reverse=True,
        )

    def resolve_item(
        self,
        name_zh: str,
        name_en: str | None,
        allowed_types: frozenset[str],
    ) -> str | None:
        lookup_zh = _VERIFIED_NAME_TYPOS.get(name_zh.strip(), name_zh)
        zh_matches = [
            row
            for row in self.by_zh.get(_norm_key(lookup_zh), ())
            if row.get("entity_type") in allowed_types
        ]
        if len(zh_matches) == 1:
            return str(zh_matches[0]["entity_id"])
        if name_en:
            en_matches = [
                row
                for row in self.by_en.get(_norm_key(name_en), ())
                if row.get("entity_type") in allowed_types
            ]
            if len(en_matches) == 1:
                return str(en_matches[0]["entity_id"])
            if len(zh_matches) > 1:
                narrowed = [
                    row for row in zh_matches
                    if _norm_key(str(row.get("name_en") or "")) == _norm_key(name_en)
                ]
                if len(narrowed) == 1:
                    return str(narrowed[0]["entity_id"])
        return None

    def resolve_armor_set(
        self,
        name_zh: str,
        name_en: str | None,
    ) -> tuple[ClassGuideEntityRef, ...]:
        if not _is_whole_armor_set_name(name_zh):
            return ()
        stem_zh = _armor_set_stem(name_zh)
        scored: list[tuple[int, int, int, list[Mapping[str, Any]]]] = []
        for gid, pieces in self.armor_groups.items():
            hits = sum(1 for row in pieces if str(row.get("name_zh") or "").startswith(stem_zh))
            if hits > 0:
                scored.append((hits, -len(pieces), -gid, pieces))
        if scored:
            scored.sort(reverse=True)
            best_pieces = scored[0][3]
            return tuple(
                ClassGuideEntityRef(
                    name=str(row.get("name_zh") or row.get("name_en") or row["entity_id"]),
                    entity_id=str(row["entity_id"]),
                )
                for row in best_pieces
            )
        stem_en = _armor_set_en_stem(name_en)
        if stem_en:
            stem_en_cf = stem_en.casefold()
            en_scored: list[tuple[int, int, int, list[Mapping[str, Any]]]] = []
            for gid, pieces in self.armor_groups.items():
                hits = sum(
                    1
                    for row in pieces
                    if str(row.get("name_en") or "").casefold().startswith(stem_en_cf)
                )
                if hits > 0:
                    en_scored.append((hits, -len(pieces), -gid, pieces))
            if en_scored:
                en_scored.sort(reverse=True)
                best_pieces = en_scored[0][3]
                return tuple(
                    ClassGuideEntityRef(
                        name=str(row.get("name_zh") or row.get("name_en") or row["entity_id"]),
                        entity_id=str(row["entity_id"]),
                    )
                    for row in best_pieces
                )
        return ()

    def resolve_item_or_multi(
        self,
        name_zh: str,
        name_en: str | None,
        allowed_types: frozenset[str],
    ) -> tuple[str | None, tuple[ClassGuideEntityRef, ...]]:
        single = self.resolve_item(name_zh, name_en, allowed_types)
        if single is not None:
            return single, ()
        if "armor" in allowed_types and _is_whole_armor_set_name(name_zh):
            set_refs = self.resolve_armor_set(name_zh, name_en)
            if set_refs:
                return None, set_refs
        # Multi-form same-name weapons (non-empty identical zh & en names + same id // 10000 weapon family)
        lookup_zh = _VERIFIED_NAME_TYPOS.get(name_zh.strip(), name_zh)
        zh_matches = [
            row
            for row in self.by_zh.get(_norm_key(lookup_zh), ())
            if row.get("entity_type") in allowed_types
        ]
        if len(zh_matches) > 1:
            en_names = {_norm_key(str(row.get("name_en") or "")) for row in zh_matches}
            tails = [str(row["entity_id"]).rsplit(":", 1)[-1] for row in zh_matches]
            families = {int(t) // 10000 for t in tails if t.isdigit()}
            if len(en_names) == 1 and next(iter(en_names)) and len(families) == 1 and all(t.isdigit() for t in tails):
                ordered = sorted(zh_matches, key=lambda row: str(row["entity_id"]))
                refs = tuple(
                    ClassGuideEntityRef(
                        name=f"{row.get('name_zh') or name_zh}（形态 {idx + 1}）",
                        entity_id=str(row["entity_id"]),
                    )
                    for idx, row in enumerate(ordered)
                )
                return None, refs
        # Compound multi-weapon line (e.g. "石像鬼大剑/戟", "死王子杖与家族头连枷")
        parts = _split_compound_weapon_parts(name_zh)
        if len(parts) >= 2:
            resolved_parts: list[ClassGuideEntityRef] = []
            for part in parts:
                part_id = self.resolve_item(part, None, allowed_types)
                if not part_id:
                    resolved_parts = []
                    break
                resolved_parts.append(ClassGuideEntityRef(name=part, entity_id=part_id))
            if resolved_parts:
                return None, tuple(resolved_parts)
        return None, ()

    def resolve_location(self, location_text: str | None) -> str | None:
        if not location_text:
            return None
        stripped = location_text.strip()
        if stripped in self.unique_locations:
            return self.unique_locations[stripped]
        for loc_name in self.sorted_location_names:
            if loc_name in stripped:
                return self.unique_locations[loc_name]
        return None


def _split_guide_line(line: str) -> tuple[str, str | None]:
    parts = _LINE_SPLIT_RE.split(line.strip(), maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip() or None
    return line.strip(), None


def _parallel_en_names(zh_lines: Sequence[str], en_text: str | None) -> list[str | None]:
    if not en_text:
        return [None] * len(zh_lines)
    en_entries = [
        _split_guide_line(line)[0]
        for line in en_text.splitlines()
        if _LINE_SPLIT_RE.search(line)
    ]
    if len(en_entries) == len(zh_lines):
        return en_entries
    return [None] * len(zh_lines)


def parse_convergence_class_notes(
    note1_zh: str | None,
    note1_en: str | None,
    note2_zh: str | None,
    note2_en: str | None,
    resolver: _GuideEntityResolver,
) -> dict[str, Any]:
    """Deterministically parse Convergence starting notes 1 & 2 preserving original order."""
    summary_lines: list[str] = []
    spell_runes: list[ClassGuideItem] = []
    armor_sets: list[ClassArmorSetGroup] = []
    recommended_weapons: list[ClassGuideItem] = []
    bound_items = 0
    total_items = 0

    if note1_zh:
        all_entry_lines_n1 = [line.strip() for line in note1_zh.splitlines() if _LINE_SPLIT_RE.search(line)]
        en_names_n1 = _parallel_en_names(all_entry_lines_n1, note1_en)
        en_cursor = 0

        mode = "intro"
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", note1_zh.strip()) if p.strip()]
        for para in paragraphs:
            para_armor_items: list[ClassGuideItem] = []
            for raw_line in para.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if _RUNE_HEADER_RE.match(line):
                    mode = "spell_runes"
                    continue
                if _ARMOR_HEADER_RE.match(line):
                    mode = "armor_sets"
                    continue
                if _LINE_SPLIT_RE.search(line):
                    en_name = en_names_n1[en_cursor] if en_cursor < len(en_names_n1) else None
                    en_cursor += 1
                    item_name, loc_text = _split_guide_line(line)
                    if mode == "intro":
                        mode = "armor_sets"
                    loc_eid = resolver.resolve_location(loc_text)
                    total_items += 1
                    if mode == "spell_runes":
                        eid = resolver.resolve_item(
                            item_name,
                            en_name,
                            frozenset({"item", "consumable", "material", "sorcery", "incantation"}),
                        )
                        if eid:
                            bound_items += 1
                        spell_runes.append(
                            ClassGuideItem(
                                name=item_name,
                                entity_id=eid,
                                location_text=loc_text,
                                location_entity_id=loc_eid,
                            )
                        )
                    else:
                        eid, linked = resolver.resolve_item_or_multi(
                            item_name,
                            en_name,
                            frozenset({"armor", "item", "consumable", "talisman"}),
                        )
                        if eid or linked:
                            bound_items += 1
                        para_armor_items.append(
                            ClassGuideItem(
                                name=item_name,
                                entity_id=eid,
                                linked_entities=linked,
                                location_text=loc_text,
                                location_entity_id=loc_eid,
                            )
                        )
                elif mode == "intro":
                    summary_lines.append(line)

            if para_armor_items:
                is_whole_set_list = any(
                    _is_whole_armor_set_name(item.name)
                    for item in para_armor_items
                )
                if is_whole_set_list:
                    for item in para_armor_items:
                        armor_sets.append(ClassArmorSetGroup(title=None, items=(item,)))
                else:
                    prefix = _common_prefix([item.name for item in para_armor_items]).rstrip("的")
                    title = (
                        f"{prefix}套装"
                        if len(para_armor_items) >= 2 and len(prefix) >= 2 and not prefix.endswith("套装")
                        else para_armor_items[0].name
                    )
                    armor_sets.append(ClassArmorSetGroup(title=title, items=tuple(para_armor_items)))

    if note2_zh:
        weapon_lines = [line.strip() for line in note2_zh.splitlines() if _LINE_SPLIT_RE.search(line)]
        en_names_n2 = _parallel_en_names(weapon_lines, note2_en)
        for idx, line in enumerate(weapon_lines):
            item_name, loc_text = _split_guide_line(line)
            en_name = en_names_n2[idx] if idx < len(en_names_n2) else None
            eid, linked = resolver.resolve_item_or_multi(
                item_name,
                en_name,
                frozenset({"weapon", "shield", "ammo"}),
            )
            loc_eid = resolver.resolve_location(loc_text)
            total_items += 1
            if eid or linked:
                bound_items += 1
            recommended_weapons.append(
                ClassGuideItem(
                    name=item_name,
                    entity_id=eid,
                    linked_entities=linked,
                    location_text=loc_text,
                    location_entity_id=loc_eid,
                )
            )
        if not summary_lines:
            for raw_line in note2_zh.splitlines():
                line = raw_line.strip()
                if not line or _WEAPON_HEADER_RE.match(line) or _LINE_SPLIT_RE.search(line):
                    break
                summary_lines.append(line)

    return {
        "summary": "\n".join(summary_lines) if summary_lines else None,
        "spell_runes": tuple(spell_runes),
        "armor_sets": tuple(armor_sets),
        "recommended_weapons": tuple(recommended_weapons),
        "total_items": total_items,
        "bound_items": bound_items,
    }


def build_vanilla_starting_classes(
    param_root: Path,
    game_zh_root: Path,
    existing_entities: Sequence[Mapping[str, Any]],
    *,
    game_version: str = "eldenring-2.7.1.0",
    captured_at: date = date(2026, 11, 27),
) -> tuple[list[Entity], list[TextDocument], list[dict[str, Any]]]:
    """Build the 12 Vanilla starting classes (including Tarnished Pack 3010-3011)."""
    chara = read_param(param_root, "CharaInitParam")
    zh_texts, _ = read_text_directory(game_zh_root, game_zh_root)
    entities_by_id = {str(e["entity_id"]): e for e in existing_entities}

    # Map class Chinese name -> GR_LineHelp description (297130-297141)
    desc_by_name: dict[str, tuple[str, TextRow]] = {}
    for rid in range(297130, 297142):
        name_row = zh_texts.get(("GR_MenuText", str(rid)))
        desc_row = zh_texts.get(("GR_LineHelp", str(rid)))
        if name_row and name_row.text and desc_row and desc_row.text:
            desc_by_name[display_text(name_row.text)] = (display_text(desc_row.text), desc_row)

    fallback_names = {
        (fam, rid): display_text(row.text or "")
        for (fam, rid), row in zh_texts.items()
        if fam in {"WeaponName", "ProtectorName", "GoodsName"} and row.text
    }

    entities: list[Entity] = []
    documents: list[TextDocument] = []
    enrichments: list[dict[str, Any]] = []

    for index, class_id in enumerate(VANILLA_CLASS_IDS):
        if class_id not in chara.rows:
            continue
        menu_id = str(288100 + index)
        menu_row = zh_texts.get(("GR_MenuText", menu_id))
        if not menu_row or not menu_row.text:
            continue
        name_zh = display_text(menu_row.text)
        name_en = VANILLA_CLASS_NAMES_EN.get(class_id)
        desc_info = desc_by_name.get(name_zh)
        description = desc_info[0] if desc_info else None
        values = chara.rows[class_id].values
        level, stats = _extract_stats(values)
        equipment, spells, items = _extract_starting_gear(
            values, entities_by_id, fallback_names=fallback_names
        )

        entity_id = f"er:class:{class_id}"
        doc_id = f"eldenring:entry:class:{class_id}:overview"
        param_ref = SourceRef(
            source_id=f"eldenring:CharaInitParam:{class_id}",
            kind="fact",
            path=f"local://eldenring/CharaInitParam#{class_id}",
            revision="sha256:" + chara.sha256,
            captured_at=captured_at,
            game_version=game_version,
            license="专有游戏参数",
            usage_restrictions="local-full",
        )
        equip_names = [e.name for e in (*equipment, *spells, *items)]
        doc_text = "\n".join(
            part
            for part in (
                f"{name_zh}" + (f"（{name_en}）" if name_en else "") + f"：游戏原版初始职业，初始等级 {level}。",
                description,
                ("初始装备与法术：" + "、".join(equip_names)) if equip_names else None,
            )
            if part
        )
        documents.append(
            TextDocument(
                schema_version=1,
                id=doc_id,
                category="职业资料",
                subcategory="class",
                language="zh-CN",
                title=name_zh,
                text=doc_text,
                metadata={
                    "dataset_id": "eldenring",
                    "content_scope": "base_game",
                    "publicly_releasable": False,
                },
                source={
                    "dataset": "eldenring",
                    "file": "regulation-bin/CharaInitParam.param.xml",
                    "license": "专有游戏参数",
                    "record_ids": [class_id],
                    "repository_url": None,
                    "revision": param_ref.revision,
                    "table": "CharaInitParam",
                    "url": param_ref.path,
                },
            )
        )
        entities.append(
            Entity(
                schema_version=1,
                entity_id=entity_id,
                game_id=f"CharaInit:{class_id}",
                entity_type="class",
                subcategory="class",
                name_zh=name_zh,
                name_en=name_en,
                aliases=(),
                is_dlc=False,
                description=description,
                verification_status="verified_by_game_id",
                evidence_document_ids=(doc_id,),
                source_refs=(param_ref,),
            )
        )
        section = StartingClassSection(
            availability="available",
            context={},
            source_refs=(
                DetailSourceRef(
                    source_id=param_ref.source_id,
                    kind="fact",
                    revision=param_ref.revision,
                    captured_at=captured_at,
                    game_version=game_version,
                    license=param_ref.license,
                    usage_restrictions=param_ref.usage_restrictions,
                ),
            ),
            data=StartingClassData(
                dataset_id="eldenring",
                level=level,
                stats=stats,
                primary_stats=(),
                summary=description,
                starting_equipment=equipment,
                starting_spells=spells,
                starting_items=items,
            ),
        )
        enrichments.append({"entity_id": entity_id, "section": section.model_dump(mode="json")})

    return entities, documents, enrichments


def build_convergence_starting_classes(
    chara_table: Any,
    chinese: Mapping[tuple[str, str], TextRow],
    english: Mapping[tuple[str, str], TextRow],
    existing_entities: Sequence[Entity],
    reference: Callable[[TextRow], SourceRef],
    map_parameter_ref: Callable[[str, str], SourceRef],
    text_hash: Callable[[str], str],
    *,
    dataset: str = "convergence",
    version: str = "3.0.2.0",
) -> tuple[list[Entity], list[TextDocument], list[dict[str, Any]], dict[str, int]]:
    """Build Convergence's 27 starting classes with order-preserving 2-note guides."""
    entity_dicts = [e.model_dump(mode="python") for e in existing_entities]
    entities_by_id = {e["entity_id"]: e for e in entity_dicts}
    resolver = _GuideEntityResolver(entity_dicts)

    # Index official GR_MenuText -> (en_name, GR_LineHelp_zh) for descriptions
    menu_info_by_zh: dict[str, tuple[str | None, str | None, list[TextRow]]] = {}
    for (fam, rid), row in chinese.items():
        if fam != "GR_MenuText" or not row.text:
            continue
        if not rid.isdigit() or not (297110 <= int(rid) <= 297150):
            continue
        zh_name = display_text(row.text)
        en_row = english.get(("GR_MenuText", rid))
        en_name = display_text(en_row.text) if en_row and en_row.text else None
        desc_row = chinese.get(("GR_LineHelp", rid))
        desc_text = display_text(desc_row.text) if desc_row and desc_row.text else None
        refs = [row]
        if desc_row and desc_row.text:
            refs.append(desc_row)
        if en_row and en_row.text:
            refs.append(en_row)
        menu_info_by_zh[zh_name] = (en_name, desc_text, refs)

    fallback_names = {
        (fam, rid): display_text(row.text or "")
        for (fam, rid), row in chinese.items()
        if fam in {"WeaponName", "ProtectorName", "GoodsName"} and row.text
    }

    entities: list[Entity] = []
    documents: list[TextDocument] = []
    enrichments: list[dict[str, Any]] = []
    total_guide_items = 0
    bound_guide_items = 0

    for index, class_id in enumerate(CONVERGENCE_CLASS_IDS):
        if class_id not in chara_table.rows:
            continue
        note1_id = str(8800 + index)
        note2_id = str(8870 + index) if index < 26 else None
        note1_title_row = chinese.get(("GoodsName", note1_id))
        note1_caption_row = chinese.get(("GoodsCaption", note1_id))
        if not note1_title_row or not note1_title_row.text:
            continue
        note1_title = display_text(note1_title_row.text)
        # "说明：扈从之路" -> "扈从"
        name_zh = note1_title.removeprefix("说明：").removesuffix("之路").strip()
        en_note1_title_row = english.get(("GoodsName", note1_id))
        en_from_note = None
        if en_note1_title_row and en_note1_title_row.text:
            raw_en = display_text(en_note1_title_row.text)
            en_from_note = re.sub(r"^Note:\s*Path of the\s+", "", raw_en, flags=re.IGNORECASE).strip()

        menu_en, menu_desc, menu_rows = menu_info_by_zh.get(name_zh, (None, None, []))
        name_en = menu_en or en_from_note

        note1_zh = display_text(note1_caption_row.text) if note1_caption_row and note1_caption_row.text else None
        note1_en_row = english.get(("GoodsCaption", note1_id))
        note1_en = display_text(note1_en_row.text) if note1_en_row and note1_en_row.text else None

        note2_caption_row = chinese.get(("GoodsCaption", note2_id)) if note2_id else None
        note2_zh = display_text(note2_caption_row.text) if note2_caption_row and note2_caption_row.text else None
        note2_en_row = english.get(("GoodsCaption", note2_id)) if note2_id else None
        note2_en = display_text(note2_en_row.text) if note2_en_row and note2_en_row.text else None

        parsed = parse_convergence_class_notes(note1_zh, note1_en, note2_zh, note2_en, resolver)
        total_guide_items += parsed["total_items"]
        bound_guide_items += parsed["bound_items"]

        values = chara_table.rows[class_id].values
        level, stats = _extract_stats(values)
        equipment, spells, items = _extract_starting_gear(
            values, entities_by_id, fallback_names=fallback_names
        )
        primary_stats = _extract_primary_stats(menu_desc, parsed["summary"], note2_zh)
        summary = menu_desc or parsed["summary"]

        entity_id = f"er:class:{class_id}"
        refs: list[SourceRef] = [map_parameter_ref("CharaInitParam", class_id)]
        for row in (*menu_rows, note1_title_row, note1_caption_row, note2_caption_row):
            if row is not None:
                refs.append(reference(row))
        unique_refs = tuple({r.source_id: r for r in refs}.values())

        guide_note_ids = tuple(
            nid
            for nid in (f"er:goods:{note1_id}", f"er:goods:{note2_id}" if note2_id and note2_caption_row else None)
            if nid and nid in entities_by_id
        )

        doc_id = f"convergence:entry:class:{class_id}:overview"
        gear_names = [e.name for e in (*equipment, *spells, *items)]
        rune_names = [r.name for r in parsed["spell_runes"]]
        weapon_names = [w.name for w in parsed["recommended_weapons"]]
        doc_parts = [
            f"{name_zh}" + (f"（{name_en}）" if name_en else "") + f"：法魂 Mod 初始职业，初始等级 {level}。",
            summary,
            ("初始装备与法术：" + "、".join(gear_names)) if gear_names else None,
            ("法术卢恩路线：" + "、".join(rune_names)) if rune_names else None,
            ("推荐武器：" + "、".join(weapon_names[:10])) if weapon_names else None,
        ]
        documents.append(
            TextDocument(
                schema_version=1,
                id=doc_id,
                category="法魂职业",
                subcategory="class",
                language="zh-CN",
                title=name_zh,
                text="\n".join(p for p in doc_parts if p),
                metadata={
                    "dataset_id": dataset,
                    "package_version": version,
                    "content_scope": "unresolved",
                    "publicly_releasable": False,
                },
                source={
                    "dataset": dataset,
                    "file": "regulation-bin/CharaInitParam.param.xml",
                    "license": "专有游戏与 Mod 参数",
                    "record_ids": [class_id],
                    "repository_url": None,
                    "revision": "sha256:" + chara_table.sha256,
                    "table": "CharaInitParam",
                    "url": f"local://convergence/CharaInitParam#{class_id}",
                },
            )
        )
        entities.append(
            Entity(
                schema_version=1,
                entity_id=entity_id,
                game_id=f"CharaInit:{class_id}",
                entity_type="class",
                subcategory="class",
                name_zh=name_zh,
                name_en=name_en,
                aliases=(),
                is_dlc=None,
                description=summary,
                verification_status="verified_by_game_id",
                evidence_document_ids=(doc_id,),
                source_refs=unique_refs,
            )
        )
        section = StartingClassSection(
            availability="available",
            context={},
            source_refs=tuple(
                DetailSourceRef(
                    source_id=r.source_id,
                    kind=r.kind,
                    revision=r.revision,
                    captured_at=r.captured_at,
                    game_version=r.game_version,
                    license=r.license,
                    usage_restrictions=r.usage_restrictions,
                )
                for r in unique_refs
            ),
            data=StartingClassData(
                dataset_id="convergence",
                level=level,
                stats=stats,
                primary_stats=primary_stats,
                summary=summary,
                starting_equipment=equipment,
                starting_spells=spells,
                starting_items=items,
                spell_runes=parsed["spell_runes"],
                armor_sets=parsed["armor_sets"],
                recommended_weapons=parsed["recommended_weapons"],
                guide_note_ids=guide_note_ids,
            ),
        )
        enrichments.append({"entity_id": entity_id, "section": section.model_dump(mode="json")})

    report = {
        "classes": len(entities),
        "guide_items_total": total_guide_items,
        "guide_items_bound": bound_guide_items,
    }
    return entities, documents, enrichments, report

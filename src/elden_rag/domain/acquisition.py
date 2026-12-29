"""Define which sourced acquisitions and conditions can support player-facing claims."""
from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256
import json
import re
from typing import Any, Literal


_TECH_TEXT_RE = re.compile(
    r"(?:"
    r"\b(?:ItemLotParam_(?:map|enemy)|ShopLineupParam(?:_Recipe)?|EquipMtrlSetParam|NpcParam|SpEffectParam)\b"
    r"|地图掉落表\s*ItemLotParam"
    r"|解锁事件旗标\s*\d+"
    r"|事件旗标\s*\d+"
    r"|槽位\s*\d+"
    r"|\bcost_type_\d+\b"
    r"|^(?:地图中配置了物品拾取记录；|该掉落槽位配置数量)"
    r"|商店条目配置；尚未确认|未绑定商店|未确认实际开放的商店"
    r"|已核对发放根|发放根|连续奖励行|同组奖励记录"
    r"|^(?:原版事件直接给予物品或动作|原版宝物、NPC或事件发放记录|需触发首领奖励|对话赠送记录)"
    r"|^(?:此商品存在解锁条件|此配方存在解锁条件|此配方未记录额外解锁旗标)"
    r"|实际商店开放和触发条件尚未核验"
    r"|回复与其他使用条件尚未完整核验"
    r"|由可使用的灵药圣杯瓶（道具250）消耗后替换为道具251"
    r"|^(?:尚未核验|未核验|未确认|unmapped|unknown)$"
    r")",
    re.IGNORECASE,
)

# Trailing audit/verification disclaimers appended to otherwise useful text
_TRAILING_AUDIT_NOTE_RE = re.compile(
    r"(?:[；;，,]\s*(?:完整触发条件|具体任务条件|具体解锁物品|具体首领身份|各触发分支|其他制作条件|出现条件|通行路线|交换或归还条件|实际商店开放|实际开放的商店|价格修正和交换材料|回复与其他使用条件)[^。；;]*?尚未(?:完整)?核验[。.]?)"
    r"|(?:（(?:掉落实例的)?直线位置参考[；;][^）]*?尚未(?:完整)?核验）)"
)

_RAW_PRICE_RE = re.compile(r"^(?:配置基础)?标价\s*(\d+)\s*(?:\(([^)]+)\)|卢恩)$")
_ZERO_RUNE_AUDIT_RE = re.compile(r"^(?:配置基础)?标价\s*0\s*卢恩(?:[；;].*尚未核验[。.]?)?$")

_CURRENCY_LABELS: dict[str, tuple[str, str]] = {
    "runes": ("卢恩", "Runes"),
    "dragon_heart": ("龙心脏", "Dragon Heart"),
    "remembrance": ("追忆", "Remembrance"),
    "lost_ashes_of_war": ("丧失战灰", "Lost Ashes of War"),
    "starlight_shard": ("星光碎片", "Starlight Shard"),
}

_INTERNAL_CONDITION_KEYS = frozenset(
    {
        "evidence_id",
        "param_row_id",
        "local_param_row_id",
        "source_flag_id",
        "source_record_id",
    }
)

_LOCATION_OPTIONAL_TYPES = frozenset({"crafting", "starting_equipment"})

# The tracker supplied a stage zone, while the same stage's QuestPath instructions
# lead elsewhere. Keep the quest link and leave its reward region unresolved.
_QUEST_ZONE_CONFLICTS = {
    "er:quest-acquisition:boggart.s3.6cb2867ee6e9": ("er:goods:820", "er:npc:133100", "er:quest:boggart:stage:s3"),
    "er:quest-acquisition:latenna.s4.63979605d223": ("er:goods:10168", "er:npc:122800", "er:quest:latenna:stage:s4"),
}
QUEST_REGION_MEMBERS = frozenset(member for member, _, _ in _QUEST_ZONE_CONFLICTS.values())
_QUEST_PATH = "8d48f8d8c7f7d392ed186848e65ee5e7165ee266"
_QUEST_ZONE_SOURCES = {
    ("er_quest_tracker", "a9d8542e5ae1625c29469ffe1bd789bb0209b446"),
    ("questpath_lang_zh_cn", _QUEST_PATH), ("questpath_lang_en", _QUEST_PATH),
}
_QUEST_ITEM_SOURCES = {"local_game_en_text", "local_game_zh_text", "local_regulation", "p9_full_mapping"}


def quest_reward_region_conflict(row: Mapping[str, Any]) -> bool:
    """Match only the two reviewed source rows, never a reduced player projection."""
    if (row.get("acquisition_type") != "quest_reward" or row.get("verification_status") != "pending_region"
            or row.get("region") != "湖之利耶尼亚" or row.get("location") or row.get("location_zh")):
        return False
    key = row.get("acquisition_id")
    if not isinstance(key, str) or _QUEST_ZONE_CONFLICTS.get(key) != (
        row.get("entity_id"), row.get("source_entity_id"), row.get("earliest_stage"),
    ):
        return False
    refs = row.get("source_refs")
    if not isinstance(refs, (list, tuple)):
        return False
    guides = set()
    for ref in refs:
        if not isinstance(ref, Mapping) or ref.get("kind") != "fact":
            return False
        source, revision = ref.get("source_id"), ref.get("revision")
        if not isinstance(source, str) or not isinstance(revision, str):
            return False
        if source not in _QUEST_ITEM_SOURCES:
            guides.add((source, revision))
    return guides == _QUEST_ZONE_SOURCES


# These AP references contain a conflicting landmark or only a product header.
# Pin the complete decoded evidence, including revisions, without copying its text.
_LANDMARK_BUILDS = ("p1-d2fe4baf7e0b5b1e", "p5-41657e2e69d7897f")
_LANDMARK_CONFLICTS = {
    # Academy event 14000731 grants lot 101060. Lot 111000 shares its flag.
    ("er:goods:8913", "7770574"): "fecf51f41d129d84438e7a2a8171648fde14d2bd271e56561bb94dcd356629a5",
    ("er:goods:10168", "7770602"): "6f62ccef0561725aee9d8df8877840a6f4386f1f5575e0160530c502645bc93c",
    # Each dungeon has an independent article-level link in both directions.
    ("er:goods:258000", "7770681"): "6ddda02d0871151c20fd658f1aab899c6dae2245a49396d533466f9c43929288",
    ("er:goods:234000", "7770682"): "896630965f5229fe1271d185292f35015e1858d5baa9a5dcc425e6c8547455a4",
    ("er:accessory:5050", "7770684"): "30a55894afb36bd6b4fceb29d77614c2156e8297cb0ecd319857d742cb45d0f7",
    ("er:goods:202000", "7770685"): "b8661885cab12b9f4ac8857d79f91d14d5f6b05f4674af26122d7e259ec8d6ea",
    ("er:goods:228000", "7770686"): "ab78378270c76f8154629bbf30e310779a9e7d7854a2b4dfac01c15c174e324a",
    ("er:goods:2008007", "7773743"): "f5be7921f7433d64fcfb2527c100c9cc4627f9dae21840f3d96766f4cf452094",
    ("er:goods:2215000", "7773758"): "ee709a0f8456f9d739574edebce350709f16a7fd6fbcfd561bbc9cc9ac8d3c7a",
    # The ash and the character share an English title. Neither supplies a location.
    ("er:goods:2219000", "7773755"): "5ca93a09f1ccc0bb3587cd78b15794a4c2955d4821f69d2b6ae6c04056f224f4",
}
DISPUTED_PLACE_MEMBERS = QUEST_REGION_MEMBERS | {member for member, _ in _LANDMARK_CONFLICTS}
_LANDMARK_FIELDS = (
    "acquisition_id", "entity_id", "region", "location", "acquisition_type", "source_entity_id",
    "requirements", "prerequisites", "earliest_stage", "is_repeatable", "local_param_row_id",
    "source_flag_id", "source_record_id", "source_tags", "verification_status", "source_refs",
)


def _landmark_fingerprint(row: Mapping[str, Any]) -> str:
    fields = {key: row[key] for key in _LANDMARK_FIELDS}
    fields["source_refs"] = sorted(fields["source_refs"], key=lambda ref: ref["source_id"])
    encoded = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(encoded.encode("utf-8")).hexdigest()


def disputed_acquisition_field(row: Mapping[str, Any]) -> Literal["region", "location"] | None:
    """Identify only the disputed part of a complete, versioned acquisition."""
    if quest_reward_region_conflict(row):
        return "region"
    member, record = row.get("entity_id"), row.get("source_record_id")
    if (not isinstance(member, str) or not isinstance(record, str)
            or row.get("member_id", member) != member or row.get("build_id") not in _LANDMARK_BUILDS):
        return None
    expected = _LANDMARK_CONFLICTS.get((member, record))
    if expected is None:
        return None
    try:
        return "location" if _landmark_fingerprint(row) == expected else None
    except (KeyError, TypeError, ValueError):
        return None


def strip_audit_suffix(text: str) -> str:
    """Remove internal verification progress suffixes while keeping actionable prefix."""
    cleaned = text.strip()
    if not cleaned:
        return ""
    # Replace "(掉落实例的直线位置参考；...尚未核验)" with clean "(直线位置参考)"
    cleaned = re.sub(
        r"（(?:掉落实例的)?直线位置参考[；;][^）]*?尚未(?:完整)?核验）",
        "（直线位置参考）",
        cleaned,
    )
    cleaned = _TRAILING_AUDIT_NOTE_RE.sub("", cleaned).strip(" ；;，,")
    return cleaned


def is_technical_placeholder(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text:
        return True
    if _ZERO_RUNE_AUDIT_RE.match(text):
        return True
    if _TECH_TEXT_RE.search(text):
        return True
    stripped = strip_audit_suffix(text)
    if not stripped:
        return True
    # If the remaining text still ends in an internal verification disclaimer
    if re.search(r"尚未(?:完整)?核验[。.]?$", stripped):
        return True
    return False


def sanitize_public_location(value: Any) -> str | None:
    """Clean a location/region string, preserving valid grace references without audit notes."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    parts = [strip_audit_suffix(seg) for seg in re.split(r"[；;]\s*(?=距赐福)", raw)]
    kept = [p for p in parts if p and not is_technical_placeholder(p)]
    if not kept:
        return None
    return "；".join(dict.fromkeys(kept))


def sanitize_public_text(text: str | None) -> str | None:
    """Strip pure technical placeholder and review-note lines from public preview text."""
    if not isinstance(text, str):
        return None
    kept: list[str] = []
    for line in text.splitlines():
        raw = line.strip()
        if not raw:
            continue
        if _TECH_TEXT_RE.search(raw) or _ZERO_RUNE_AUDIT_RE.match(raw):
            continue
        cleaned = strip_audit_suffix(raw)
        if not cleaned or is_technical_placeholder(cleaned):
            continue
        kept.append(cleaned)
    joined = "\n".join(kept).strip()
    return joined or None


def _format_currency_item(
    currency: str,
    quantity: int | float,
    output_quantity: Any = None,
) -> tuple[str, str] | None:
    labels = _CURRENCY_LABELS.get(currency)
    if labels is None:
        return None
    zh_unit, en_unit = labels
    qty_str = (
        str(int(quantity))
        if isinstance(quantity, (int, float)) and float(quantity).is_integer()
        else str(quantity)
    )
    zh = f"{qty_str} {zh_unit}"
    en = f"{qty_str} {en_unit}"
    if isinstance(output_quantity, int) and output_quantity > 1:
        zh += f"（获得 ×{output_quantity}）"
        en += f" (yields ×{output_quantity})"
    return zh, en


def sanitize_condition_item(item: Any) -> Any | None:
    """Sanitize a single requirement or prerequisite item for public display."""
    if isinstance(item, str):
        raw = item.strip()
        if not raw or _TECH_TEXT_RE.search(raw) or _ZERO_RUNE_AUDIT_RE.match(raw):
            return None
        match = _RAW_PRICE_RE.match(strip_audit_suffix(raw))
        if match:
            currency = (match.group(2) or "runes").strip()
            formatted = _format_currency_item(currency, int(match.group(1)))
            return formatted[0] if formatted else None
        cleaned = strip_audit_suffix(raw)
        if not cleaned or is_technical_placeholder(cleaned):
            return None
        return cleaned

    if not isinstance(item, Mapping):
        return None

    # Unmapped internal audit placeholder without any verified target entity
    mapping_status = str(item.get("mapping_status") or "").strip().casefold()
    has_entity_raw = isinstance(item.get("entity_id"), str) and bool(str(item.get("entity_id")).strip())
    if mapping_status == "unmapped" and not has_entity_raw:
        return None

    cleaned_dict: dict[str, Any] = {
        k: v for k, v in item.items() if k not in _INTERNAL_CONDITION_KEYS and v is not None
    }

    currency = cleaned_dict.get("currency")
    quantity = cleaned_dict.get("quantity")
    output_quantity = cleaned_dict.get("output_quantity")
    if isinstance(currency, str) and isinstance(quantity, (int, float)) and not isinstance(quantity, bool):
        if currency == "runes" and quantity == 0:
            raw_zh = str(cleaned_dict.get("summary_zh") or "")
            if "尚未核验" in raw_zh:
                return None
        formatted = _format_currency_item(currency, quantity, output_quantity)
        if formatted is not None:
            cleaned_dict["summary_zh"] = formatted[0]
            cleaned_dict["summary_en"] = formatted[1]
            return cleaned_dict
        if is_technical_placeholder(currency):
            cleaned_dict.pop("currency", None)
            cleaned_dict.pop("quantity", None)

    for field in ("summary_zh", "summary_en", "summary", "description", "text"):
        val = cleaned_dict.get(field)
        if not isinstance(val, str):
            continue
        raw = val.strip()
        stripped_first = strip_audit_suffix(raw)
        raw_match = _RAW_PRICE_RE.match(stripped_first)
        if raw_match:
            currency = (raw_match.group(2) or "runes").strip()
            qty = int(raw_match.group(1))
            if currency == "runes" and qty == 0 and "尚未核验" in raw:
                cleaned_dict.pop(field, None)
                continue
            formatted = _format_currency_item(currency, qty, output_quantity)
            if formatted is not None:
                cleaned_dict["summary_zh"] = formatted[0]
                cleaned_dict["summary_en"] = formatted[1]
                continue
            cleaned_dict.pop(field, None)
            continue
        if _TECH_TEXT_RE.search(raw) or _ZERO_RUNE_AUDIT_RE.match(raw):
            cleaned_dict.pop(field, None)
            continue
        stripped = stripped_first
        if not stripped or is_technical_placeholder(stripped):
            cleaned_dict.pop(field, None)
        else:
            cleaned_dict[field] = stripped

    has_readable_text = any(
        isinstance(cleaned_dict.get(field), str) and cleaned_dict[field].strip()
        for field in ("summary_zh", "summary_en", "summary", "description", "text")
    )
    has_entity = isinstance(cleaned_dict.get("entity_id"), str) and bool(cleaned_dict["entity_id"].strip())
    if not has_readable_text and not has_entity:
        return None
    return cleaned_dict


def sanitize_condition_value(value: Any) -> Any | None:
    if value is None:
        return None
    if isinstance(value, Mapping) and not value:
        return {}
    if isinstance(value, (list, tuple)):
        items = [sanitized for item in value if (sanitized := sanitize_condition_item(item)) is not None]
        return tuple(items) if isinstance(value, tuple) else items
    return sanitize_condition_item(value)


def sanitize_acquisition_fields(row: Mapping[str, Any]) -> dict[str, Any]:
    """Strip technical placeholder and audit-progress strings while keeping valid fields."""
    region = sanitize_public_location(row.get("region"))
    location = sanitize_public_location(row.get("location"))
    region_zh = sanitize_public_location(row.get("region_zh"))
    location_zh = sanitize_public_location(row.get("location_zh"))
    disputed = disputed_acquisition_field(row)
    if disputed == "region":
        region = region_zh = None
    elif disputed == "location":
        location = location_zh = None

    requirements = sanitize_condition_value(row.get("requirements"))
    if isinstance(requirements, (list, tuple)) and not requirements:
        requirements = None

    raw_prereqs = row.get("prerequisites")
    if isinstance(raw_prereqs, (list, tuple)):
        prerequisites: tuple[Any, ...] = tuple(
            sanitized for item in raw_prereqs if (sanitized := sanitize_condition_item(item)) is not None
        )
    elif raw_prereqs is not None:
        single = sanitize_condition_item(raw_prereqs)
        prerequisites = (single,) if single is not None else ()
    else:
        prerequisites = ()

    updated = dict(row)
    updated["region"] = region
    updated["location"] = location
    if "region_zh" in updated:
        updated["region_zh"] = region_zh
    if "location_zh" in updated:
        updated["location_zh"] = location_zh
    updated["requirements"] = requirements
    updated["prerequisites"] = prerequisites
    return updated


def sanitize_acquisition_dict(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return a player-actionable copy for rendering, or None if no actionable evidence remains."""
    updated = sanitize_acquisition_fields(row)
    acq_type = str(updated.get("acquisition_type") or "unknown")
    has_place = bool(
        updated.get("region")
        or updated.get("location")
        or updated.get("region_zh")
        or updated.get("location_zh")
    )
    has_reqs = updated.get("requirements") not in (None, (), [], {})
    has_prereqs = bool(updated.get("prerequisites"))
    has_actionable = bool(
        has_place
        or updated.get("source_entity_id")
        or updated.get("earliest_stage")
        or has_reqs
        or has_prereqs
    )
    if acq_type in _LOCATION_OPTIONAL_TYPES and (has_actionable or updated.get("source_refs")):
        has_actionable = True
    if not has_actionable:
        return None
    return updated

"""Shared public presentation projector for acquisition & preview text.

Separates internal verification notes (award roots, row numbers, mapping progress,
raw parameter/flag identifiers) from player-actionable acquisition records across
Detail API, Search previews, Evidence summaries, and SSR pages.
"""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

UNCONFIRMED_ACQUISITION_ZH = "暂未确认获取方式。"
UNCONFIRMED_ACQUISITION_EN = "Acquisition method unconfirmed."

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


def format_condition_texts(value: Any, *, is_en: bool) -> list[str]:
    """Extract clean human-readable strings from requirements/prerequisites for SSR."""
    if value is None:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    texts: list[str] = []
    for raw in items:
        item = sanitize_condition_item(raw)
        if item is None:
            continue
        if isinstance(item, str):
            texts.append(item)
            continue
        if isinstance(item, Mapping):
            chosen = (
                item.get("summary_en")
                or item.get("summary")
                or item.get("description")
                or item.get("text")
                or item.get("summary_zh")
                if is_en
                else item.get("summary_zh")
                or item.get("summary")
                or item.get("description")
                or item.get("text")
                or item.get("summary_en")
            )
            if isinstance(chosen, str) and chosen.strip():
                texts.append(chosen.strip())
    return texts


def format_region_and_location(region: str | None, location: str | None) -> str:
    """Join region and location without duplicating leading 'Region :: ' prefixes."""
    reg = region.strip() if isinstance(region, str) and region.strip() else None
    loc = location.strip() if isinstance(location, str) and location.strip() else None
    if reg and loc:
        pattern = re.compile(rf"^{re.escape(reg)}\s*(?:::|·|\||—|–)\s*", re.IGNORECASE)
        stripped = pattern.sub("", loc).strip()
        loc = stripped or None
        if loc and loc.casefold() == reg.casefold():
            loc = None
    return " · ".join(dict.fromkeys(part for part in (reg, loc) if part))


_GRACE_DISTANCE_RE = re.compile(
    r'^距赐福[“"「]([^”"」]+)[”"」]约\s*(\d+(?:\.\d+)?)\s*米(?:（[^）]*）|\([^)]*\))?$'
)


def collapse_grace_distances(raw: str) -> str:
    """Merge repeated distance measurements referencing the same Site of Grace."""
    parts = [strip_audit_suffix(seg) for seg in re.split(r"[；;]\s*", raw)]
    parts = [p for p in parts if p and not is_technical_placeholder(p)]
    if not parts:
        return ""
    grouped: dict[str, list[float]] = {}
    order: list[str] = []
    remainder: list[str] = []
    for part in parts:
        match = _GRACE_DISTANCE_RE.match(part)
        if not match:
            remainder.append(part)
            continue
        grace = match.group(1).strip()
        dist = float(match.group(2))
        if grace not in grouped:
            grouped[grace] = []
            order.append(grace)
        grouped[grace].append(dist)
    if not grouped or remainder:
        return "；".join(dict.fromkeys(parts))
    formatted: list[str] = []
    for grace in sorted(order, key=lambda g: (min(grouped[g]), -len(grouped[g]), g)):
        dists = grouped[grace]
        lo = int(min(dists)) if float(min(dists)).is_integer() else min(dists)
        hi = int(max(dists)) if float(max(dists)).is_integer() else max(dists)
        dist_str = f"约 {lo} 米" if lo == hi else f"约 {lo}–{hi} 米"
        if len(dists) > 1:
            formatted.append(f"赐福「{grace}」附近（{len(dists)} 处，{dist_str}）")
        else:
            formatted.append(f"赐福「{grace}」附近（{dist_str}）")
    return "；".join(formatted)


def needs_location_placeholder(rec: Mapping[str, Any]) -> bool:
    """Partial records omit unknown locations rather than fabricating placeholders."""
    _ = rec
    return False

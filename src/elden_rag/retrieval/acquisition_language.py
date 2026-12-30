"""Explicit acquisition qualifiers shared by spoken and catalogue filters."""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
import re
from typing import Any

from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.condition_targets import ARMOR_TARGETS
from elden_rag.retrieval.condition_vocabulary import has_english_target, plural_class_spans
from elden_rag.retrieval.route_frames import (
    ACQUISITION,
    DIRECTIONS,
    METHOD,
    METHODS,
    excluded,
    off_topic,
    remove_frame,
    unsupported_prerequisite,
)
from elden_rag.retrieval.route_prices import CURRENCY, PRICE, parse_price


_REGIONS = {
    "limgrave": ("宁姆格福",), "caelid": ("盖利德",),
    "liurnia": ("湖之利耶尼亚", "利耶尼亚", "Liurnia of the Lakes"),
    "altus": ("亚坛高原", "Altus Plateau"), "scadu altus": ("幽影亚坛",),
    "weeping": ("啜泣半岛", "Weeping Peninsula"), "leyndell": ("王城罗德尔", "罗德尔"),
    "gravesite": ("墓地平原", "Gravesite Plain"), "roundtable hold": ("圆桌厅堂", "圆桌大厅"),
    "mountaintops of the giants": ("巨人山顶",), "consecrated snowfield": ("化圣雪原",),
    "mt. gelmir": ("格密尔火山", "Mt Gelmir"), "stormveil": ("史东薇尔城", "Stormveil Castle"),
    "ainsel river": ("安瑟尔河",), "siofra river": ("希芙拉河",),
    "mohgwyn": ("蒙格温王朝", "Mohgwyn Palace"), "deeproot depths": ("深根底层",),
    "farum azula": ("逐渐崩毁的法姆·亚兹拉", "逐渐崩毁的法姆亚兹拉", "Crumbling Farum Azula"),
    "raya lucaria academy": ("雷亚卢卡利亚魔法学院", "魔法学院雷亚卢卡利亚"),
    "shadow keep": ("幽影城",), "cerulean": ("青蓝海岸", "Cerulean Coast"),
}
_ALIASES = {normalize_query(alias): name for name, aliases in _REGIONS.items() for alias in (name, *aliases)}
_REGION = re.compile(
    r"(?<![a-z])(?:" + "|".join(map(re.escape, sorted(_ALIASES, key=len, reverse=True))) + r")(?![a-z])",
    re.IGNORECASE,
)
_PREREQUISITE = (
    r"(?:要求|需要|有)?前置(?:条件|要求|任务)?(?:为|是|[:：])?|"
    r"\b(?:(?:with|has|have|having|requires?|requiring) (?:an? )?)?"
    r"(?:documented )?prerequisites?(?: of| is|:)?|\b(?:requires?|requiring)\b:?"
)
_LOCATION = r"(?:获取)?地点(?:为|是|[:：])?|\blocation(?: is|:)?"
_QUOTED = re.compile(
    rf"(?:(?P<prerequisite>{_PREREQUISITE})|(?P<location>{_LOCATION})|"
    r"(?P<at>(?:可以|能够?|可|能否)?在|于|\bat\b|\bin\b))"
    r'\s*(?P<open>[「“"『])(?P<exact>[^」”"』\n]{1,160})(?P<close>[」”"』])', re.I,
)
_CLOSERS = {"「": "」", "“": "”", '"': '"', "『": "』"}
_EXCLUSION_ISSUE = "无法用缺失的获取记录排除某种来源，请改为指定希望核对的获取方式。"
_UNCONFIRMED_ISSUE = "获取方式、价格或前置条件尚未明确，请分开查询或指定一条路线。"
_QUOTES_ISSUE = "请用成对的引号写明获取地点或前置条件。"
_DOCUMENTED = re.compile(
    r"(?:(?<!没)有(?:明确|已知)?|需要(?:满足)?)前置(?:条件|说明|要求|(?=的|[?？,， ]|$))|"
    r"\b(?:with|has|have|having) (?:an? )?(?:documented )?prerequisites?\b"
    r"(?=\s*(?:[,.?!;]|$|\b(?:and|in|from|at|sold)\b))", re.I,
)
_INCOMPLETE = re.compile(rf'(?:{_PREREQUISITE}|{_LOCATION})\s*[「“"『]', re.I)
_INCOMPLETE_LOCATION = re.compile(r'(?:在|于|\bat\b|\bin\b)\s*[「“"『]|地点(?:为|是|[:：])', re.I)
_UNCONFIRMED = re.compile(
    r"(?:首领|头目|boss)(?:会)?掉落|(?:敌人|小怪|怪物)(?:不|无法|不会)掉落|不(?:用|需要)?买|"
    r"(?:买|购|捡|刷)不到|(?:商人|商店|店铺)(?:不|不会)(?:卖|出售|售卖|贩卖)|"
    r"\b(?:(?:drops? from|dropped by) (?:a |the )?boss(?:es)?|"
    r"(?:enemies|mobs|monsters) (?:never|do not|don['’]t) drop|"
    r"(?:with|has|have|having) (?:an? )?prerequisites?)\b", re.I,
)
_TARGET = re.compile(
    r"武器|护符|盾牌|防具|道具|物品|消耗品|材料|魔法|祷告|战灰|骨灰|有哪些|"
    r"\b(?:weapons?|talismans?|shields?|items?|armou?r|consumables?|materials?)\b", re.I,
)


def canonical_region(value: str) -> str:
    name = normalize_query(value)
    return _ALIASES.get(name, name)


def region_names(value: str) -> tuple[str, ...]:
    """Return the canonical key and its known aliases, or no names for an unknown region."""
    key = canonical_region(value)
    return (key, *_REGIONS[key]) if key in _REGIONS else ()


def route_conflict(
    route: Mapping[str, Any], *, region: str | None, method: str | None,
    catalog_regions: tuple[str, ...], catalog_methods: tuple[str, ...],
) -> str | None:
    """A manual union is disjoint only when all its keys are understood."""
    wanted = route.get("region")
    if wanted in _REGIONS:
        for values in (catalog_regions, (region,) if region else ()):
            names = {canonical_region(value) for value in values}
            if names and names <= _REGIONS.keys() and wanted not in names:
                return "输入中的获取区域与手动筛选冲突，请调整其中一项。"
    wanted = "merchant" if route.get("price") else route.get("method")
    if wanted in METHODS:
        for values in (catalog_methods, (method,) if method else ()):
            if values and set(values) <= METHODS and wanted not in values:
                return "输入中的获取方式与手动筛选冲突，请调整其中一项。"
    return None


def canonical_catalog_regions(
    values: Iterable[str], available: Mapping[str, str] | Iterable[str],
) -> list[str]:
    """Resolve labels in this catalogue without silently dropping unknown filters."""
    labels = available if isinstance(available, Mapping) else dict.fromkeys(available, "")
    resolved = []
    for raw in values:
        name = canonical_region(raw)
        if not name:
            raise ValueError("获取区域不能为空。")
        if raw in labels:
            key = raw
        else:
            matches = [key for key, label in labels.items()
                       if canonical_region(key) == name or (label and canonical_region(label) == name)]
            if not matches:
                raise ValueError(f"当前资料库中找不到获取区域「{raw}」，请使用筛选列表中的区域。")
            if len(matches) > 1:
                raise ValueError(f"「{raw}」对应多个获取区域，请在筛选列表中选择具体区域。")
            key = matches[0]
        if key not in resolved:
            resolved.append(key)
    return resolved


def _region_query(text: str, has_method: bool) -> bool:
    if has_method:
        return True
    return bool(ACQUISITION.search(text) and not DIRECTIONS.search(text))


def route_qualifier_spans(text: str) -> tuple[tuple[int, int], ...]:
    """An explicit place or prerequisite identifies a route, not its reward."""
    quoted = tuple(_QUOTED.finditer(text)) if any(c in text for c in _CLOSERS) else ()
    surface = _QUOTED.sub(lambda m: " " * len(m[0]), text) if quoted else text
    if off_topic(surface):
        return ()
    methods = tuple(METHOD.finditer(surface))
    on_route = _region_query(surface, bool(methods))
    spans = [m.span() for m in quoted if not m["at"] or on_route]
    if methods and plural_class_spans(surface):
        spans.extend(m.span() for m in methods)
    if spans or on_route or (CURRENCY.search(surface) and PRICE.search(surface)):
        spans.extend(m.span() for m in _REGION.finditer(text))
    return tuple(spans)


def _has_target(text: str, supplied: bool, weapon_targets: Collection[str]) -> bool:
    return bool((supplied and not DIRECTIONS.search(text)) or _TARGET.search(text)
                or plural_class_spans(text) or has_english_target(text, ARMOR_TARGETS) or any(
                    text.startswith(label) or f"的{label}" in text or f"些{label}" in text
                    for label in (*weapon_targets, *ARMOR_TARGETS)
                ))


def _negated(match: re.Match[str]) -> bool:
    before = match.string[max(0, match.start() - 88):match.start()]
    if match.re is METHOD:
        before = _REGION.sub("", before)
    elif match.re is _REGION:
        before = METHOD.sub("", before)
    return excluded(before, match.string[match.end():])


@dataclass(frozen=True, slots=True)
class AcquisitionTerms:
    text: str
    selected: dict[str, Any]
    applied: tuple[dict[str, str], ...]
    issues: tuple[str, ...]
    alternatives: int = 0


def acquisition_terms(
    text: str, ignored: tuple[str, ...], *, weapon_targets: Collection[str] = (), target_supplied: bool = False,
) -> AcquisitionTerms:
    has_quotes = any(c in text for c in _CLOSERS)
    surface = _QUOTED.sub(" ", text) if has_quotes else text
    if off_topic(surface):
        return AcquisitionTerms(text, {}, (), ())
    selected: dict[str, Any] = {}
    applied: list[dict[str, str]] = []
    issues: list[str] = []
    alternatives = 0
    currency = CURRENCY.search(surface) is not None
    merchant = currency and any(m.lastgroup == "merchant" for m in METHOD.finditer(surface))
    literal_place = has_quotes and _region_query(surface, bool(METHOD.search(surface)))

    def accept(key: str, value: Any, match: re.Match[str], english: str = "") -> str:
        token = "route:" + key
        if token in ignored:
            return " "
        if key != "method" and _negated(match):
            issues.append(_EXCLUSION_ISSUE)
        elif key in selected and selected[key] != value:
            issues.append("同一获取路线包含多个不同条件，请分别查询。")
        elif key not in selected:
            selected[key] = value
            applied.append({"id": token, "label": match[0].strip(), **({"label_en": english} if english else {})})
        return " "

    def qualifier(match: re.Match[str]) -> str:
        if match["at"] and not literal_place:
            return match[0]
        value = match["exact"].strip()
        if not value or _CLOSERS[match["open"]] != match["close"]:
            issues.append(_QUOTES_ISSUE)
            return " "
        if match["prerequisite"]:
            return accept("prerequisite", value, match)
        if match["at"] and canonical_region(value) in _REGIONS:
            return accept("region", canonical_region(value), match)
        return accept("location", value, match)

    def price(match: re.Match[str]) -> str:
        try:
            value = parse_price(match, merchant=merchant)
        except ValueError as exc:
            if "route:price" not in ignored:
                issues.append(str(exc))
            return " "
        if not value:
            return match[0]
        english = f"{value['value']} ≤ Price ≤ {value['upper']} runes" if "upper" in value else ""
        return accept("price", value, match, english)

    residual = _QUOTED.sub(qualifier, text) if surface != text else text
    if has_quotes and _INCOMPLETE.search(residual):
        issues.append(_QUOTES_ISSUE)
    else:
        residual = _DOCUMENTED.sub(lambda m: accept("prerequisite", True, m), residual)
    if unsupported_prerequisite(residual):
        issues.append("无法从缺失记录推断前置条件，请指定前置原文或查询有前置说明的路线。")
    if currency:
        residual = PRICE.sub(price, residual)
    methods = tuple(METHOD.finditer(residual))
    if _UNCONFIRMED.search(residual) and _has_target(residual, target_supplied, weapon_targets):
        issues.append(_UNCONFIRMED_ISSUE)
    if (selected or residual != text or (_region_query(residual, bool(methods)) and _REGION.search(residual))
            or (methods and (_has_target(residual, target_supplied, weapon_targets) or len(methods) > 1))):
        if _INCOMPLETE_LOCATION.search(residual):
            issues.append(_QUOTES_ISSUE)
        # A single negative can govern a whole phrase, e.g. "不从商人处购买".
        if "route:method" not in ignored and any(_negated(m) for m in methods):
            issues.append(_EXCLUSION_ISSUE)
        else:
            residual = METHOD.sub(lambda m: accept("method", m.lastgroup, m), residual)
        residual = _REGION.sub(lambda m: accept("region", canonical_region(m[0]), m), residual)
        alternatives = len(re.findall(r"或|\bor\b", residual, re.I))
        if re.search(r"掉落|才能|前置|(?:售价|价格|标价)\s*\d"
                     r"|-?\d\s*(?:卢恩|盧恩|runes?\b)", residual, re.I):
            issues.append(_UNCONFIRMED_ISSUE)
        if "price" in selected and selected.get("method", "merchant") != "merchant":
            issues.append("卢恩售价仅对应商人出售的获取路线。")
        from_shop = "price" in selected or any(m.lastgroup == "merchant" for m in methods)
        residual = remove_frame(residual, merchant=from_shop)
    return AcquisitionTerms(residual, selected, tuple(applied), tuple(dict.fromkeys(issues)), alternatives)

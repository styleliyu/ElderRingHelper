"""Explicit acquisition qualifiers shared by spoken and catalogue filters."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import re
from typing import Any

from elden_rag.retrieval.base import normalize_query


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
_METHODS = {
    "merchant": (
        r"(?:从|向)?商人(?:处|那里|售卖|出售|贩卖)|(?:可以|能)?(?:买到|购买|购入)|售卖|出售|贩卖|"
        r"\b(?:sold(?: by merchants?)?|from merchants?|purchasable|buy(?: from merchants?)?)\b"
    ),
    "enemy_drop": r"(?:击败)?(?:敌人|小怪|怪物)(?:后)?掉落|\b(?:enemy drops?|dropped by enemies)\b",
    "boss_reward": r"(?:首领|头目|boss)(?:战)?奖励|\bboss rewards?\b",
    "chest": r"(?:开|打开)?宝箱(?:里|中)?(?:获得|开出)?|\b(?:from )?chests?\b",
    "pickup": r"(?:可以|能)?(?:拾取|捡到|捡取)|\b(?:pickups?|picked up)\b",
    "quest_reward": r"(?:任务|支线)(?:的)?奖励|\bquest rewards?\b",
    "remembrance_exchange": r"追忆(?:交换|兑换)|\bremembrance exchanges?\b",
}
_METHOD = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in _METHODS.items()), re.I)
_PREREQUISITE = re.compile(
    r'(?:前置(?:条件|要求)?(?:为|是|[:：])?|\b(?:requires?|prerequisite)\b:?)\s*'
    r'[「“"](?P<exact>[^」”"\n]{1,160})[」”"]|(?<!没)有(?:明确|已知)?前置(?:条件|说明|要求)'
    r'|\b(?:with|has|have) (?:documented )?prerequisites?\b', re.I,
)
_PRICE_BOUNDS = {
    "lt": ("低于", "小于", "不到", "<", "under", "below", "less than"),
    "le": ("不超过", "不高于", "最多", "至多", "<=", "≤", "at most", "no more than", "up to"),
    "gt": ("高于", "超过", "大于", ">", "over", "above", "more than"),
    "ge": ("不低于", "至少", ">=", "≥", "at least", "no less than"),
    "eq": ("等于", "=", "exactly"),
}
_OPERATORS = {alias: key for key, terms in _PRICE_BOUNDS.items() for alias in terms}
_PRICE = re.compile(
    r"(?P<label>售价|标价|价格|卖价|花费|\b(?:costs?|costing|priced at)\b)?\s*"
    r"(?P<op>" + "|".join(map(re.escape, sorted(_OPERATORS, key=len, reverse=True))) + r")?"
    r"\s*(?P<n>[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,12})\s*(?:卢恩|盧恩|runes?\b)"
    r"(?P<suffix>以内|以下|以上)?", re.I,
)
_ROUTE_CUES = re.compile(r"获得|获取|捡到|买|卖|商人|掉落|出售|\b(?:obtain|acquire|buy|sold|merchants?)\b", re.I)
_UNSUPPORTED = re.compile(
    r"无(?:需)?前置|没有前置|不需要前置|前置(?:条件|要求)?(?:为|是|[:：])|"
    r"(?:击败|打倒|完成).{1,35}(?:之后|以后|才能|方可)|"
    r"\b(?:without|no) (?:any )?prerequisites?\b", re.I,
)


def canonical_region(value: str) -> str:
    name = normalize_query(value)
    return _ALIASES.get(name, name)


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


def route_qualifier_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Region and prerequisite mentions identify a route, not its reward."""
    spans = [m.span() for m in _PREREQUISITE.finditer(text)]
    if spans or _ROUTE_CUES.search(text) or _METHOD.search(text) or _PRICE.search(text):
        spans.extend(m.span() for m in _REGION.finditer(text))
    return tuple(spans)


@dataclass(frozen=True, slots=True)
class AcquisitionTerms:
    text: str
    selected: dict[str, Any]
    applied: tuple[dict[str, str], ...]
    issues: tuple[str, ...]


def acquisition_terms(text: str, ignored: tuple[str, ...]) -> AcquisitionTerms:
    selected, applied, issues = {}, [], []

    def accept(key: str, value: Any, match: re.Match[str]) -> str:
        token = "route:" + key
        if token not in ignored:
            if key in selected and selected[key] != value:
                issues.append("同一获取路线包含多个不同条件，请分别查询。")
            elif key not in selected:
                selected[key] = value
                applied.append({"id": token, "label": match[0].strip()})
        return " "

    def price(match: re.Match[str]) -> str:
        if not (match["label"] or match["op"] or match["suffix"] or _METHOD.search(text)):
            return match[0]
        if re.search(r"[-+\d.]$|\d,$", match.string[:match.start()]):
            issues.append("请用非负整数指定卢恩价格。")
        if match["op"] and match["suffix"]:
            issues.append("请只指定一个价格比较方式。")
        suffix = {"以内": "le", "以下": "le", "以上": "ge"}.get(match["suffix"], "eq")
        op = _OPERATORS.get((match["op"] or "").casefold(), suffix)
        return accept("price", {"operator": op, "value": int(match["n"].replace(",", ""))}, match)

    residual = _PREREQUISITE.sub(lambda m: accept("prerequisite", m["exact"] or True, m), text)
    if _UNSUPPORTED.search(residual):
        issues.append("无法从缺失记录推断前置条件，请指定前置原文或查询有前置说明的路线。")
    if re.search(r"卢恩|盧恩|\brunes?\b", residual, re.I):
        residual = _PRICE.sub(price, residual)
    methods = tuple(_METHOD.finditer(residual))
    regions = tuple(_REGION.finditer(residual))
    has_target = re.search(
        r"武器|护符|盾牌|防具|道具|物品|魔法|祷告|战灰|骨灰|有哪些|\b(?:weapons?|talismans?|shields?|items?)\b",
        residual, re.I,
    )
    if (selected or residual != text or (regions and (_ROUTE_CUES.search(residual) or methods))
            or (methods and (has_target or len(methods) > 1))):
        residual = _METHOD.sub(lambda m: accept("method", m.lastgroup, m), residual)
        residual = _REGION.sub(lambda m: accept("region", canonical_region(m[0]), m), residual)
        if re.search(r"或|掉落|才能|前置|(?:售价|价格|标价)\s*\d|\b(?:or|except|not|without)\b"
                     r"|-?\d\s*(?:卢恩|盧恩|runes?\b)", residual, re.I):
            issues.append("获取方式、价格或前置条件尚未明确，请分开查询或指定一条路线。")
        residual = re.sub(r"(?:可以|能)?(?:获得|获取)|(?:在|从|向)(?=\s)|\b(?:obtainable|acquired|from)\b",
                          " ", residual, flags=re.I)
    return AcquisitionTerms(residual, selected, tuple(applied), tuple(issues))

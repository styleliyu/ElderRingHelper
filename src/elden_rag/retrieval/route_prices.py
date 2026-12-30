"""Parse integer rune prices separately from weapon stats and upgrade costs."""
from __future__ import annotations

import re
from typing import Any

from elden_rag.retrieval.condition_language import chinese_integer


_PRICE_BOUNDS = {
    "lt": ("低于", "小于", "不到", "少于", "<", "under", "below", "less than", "fewer than"),
    "le": ("不超过", "不高于", "不多于", "不大于", "小于等于", "小于或等于", "最多", "至多", "<=", "≤",
           "at most", "no more than", "up to", "less than or equal to", "at or below"),
    "gt": ("高于", "超过", "大于", ">", "over", "above", "more than"),
    "ge": ("不低于", "不少于", "不小于", "大于等于", "大于或等于", "至少", ">=", "≥", "at least", "no less than",
           "no fewer than", "greater than or equal to", "at or above"),
    "eq": ("等于", "=", "exactly"),
}
_OPERATORS = {alias: key for key, terms in _PRICE_BOUNDS.items() for alias in terms}
_COMPARISON = "|".join(map(re.escape, sorted(_OPERATORS, key=len, reverse=True)))
_SUFFIXES = {"以内": "le", "以下": "le", "以上": "ge", "or less": "le", "or fewer": "le", "or more": "ge"}
_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,12}|[零〇一二两三四五六七八九十百千]{1,12})"
_UNIT = r"(?:卢恩|盧恩|runes?\b)"
CURRENCY = re.compile(_UNIT, re.I)
PRICE = re.compile(
    r"(?:(?P<label>(?:售价|标价|价格|卖价|定价)(?:为|是|[:：])?|(?:可以|能|可)?(?:花费?|只要|只需)|"
    r"\b(?:costs?|costing|priced(?: at(?=\s*\d))?|price(?: of)?)\b)\s*)?"
    rf"(?:(?P<op>{_COMPARISON}|介于|在|\bbetween\b|\bfrom\b)\s*)?"
    rf"(?P<value>{_NUMBER})"
    rf"(?:\s*(?:{_UNIT}\s*)?(?P<join>到|至|和|与|~|～|[-–]|and|but|to|并且|且|但)\s*"
    rf"(?:(?P<second>{_COMPARISON})\s*)?(?P<upper>{_NUMBER}))?"
    rf"\s*{_UNIT}(?P<suffix>之间|以内|以下|以上|\s+or (?:less|fewer|more)\b)?", re.I,
)


def _amount(token: str) -> int:
    return int(token.replace(",", "")) if token[0].isdigit() else chinese_integer(token)


def parse_price(match: re.Match[str], *, merchant: bool) -> dict[str, Any] | None:
    op = (match["op"] or "").casefold()
    suffix = (match["suffix"] or "").casefold().strip()
    if not match["label"] and re.search(
        r"(?:重量|力量|力气|灵巧|敏捷|智力|信仰|感应|专注值|精力|积累|等级|强化|weight|strength|dexterity|level)"
        r"(?:需求|要求|门槛|消耗)?\s*(?:为|是|[:：])?\s*$", match.string[:match.start()], re.I,
    ):
        raise ValueError("属性数值不能使用卢恩，请为价格单独写明售价。")
    if re.search(r"[-+\d.]$|\d,$", match.string[:match.start()].rstrip()):
        raise ValueError("请用非负整数指定卢恩价格。")
    if not (merchant or match["label"] or op or suffix or match["upper"]):
        return None
    low = _amount(match["value"])
    if match["upper"]:
        high = _amount(match["upper"])
        join = match["join"].casefold()
        if match["second"]:
            bounds = (_OPERATORS.get(op), _OPERATORS[match["second"].casefold()])
            if join not in ("和", "与", "and", "but", "并且", "且", "但") or set(bounds) != {"ge", "le"} or suffix:
                raise ValueError("请用包含两端的价格区间，如售价在500到800卢恩之间。")
            if bounds[0] == "le":
                low, high = high, low
        elif (op not in ("", "介于", "在", "between", "from") or suffix not in ("", "之间")
                or (join in ("和", "与", "and", "but", "并且", "且", "但") and op not in ("介于", "在", "between"))):
            raise ValueError("请明确卢恩价格的两个边界。")
        if low > high:
            raise ValueError("请按从低到高的顺序指定一个卢恩价格区间。")
        return {"operator": "between", "value": low, "upper": high}
    if op == "在" and suffix in _SUFFIXES:
        op = ""
    if op in ("在", "介于", "from", "between") or suffix == "之间" or (op and suffix):
        raise ValueError("请只指定一个价格比较方式。")
    return {"operator": _OPERATORS.get(op, _SUFFIXES.get(suffix, "eq")), "value": low}

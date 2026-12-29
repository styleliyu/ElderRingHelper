"""把玩家报出的能力值转换为装备需求上限。"""
from __future__ import annotations

import re

from elden_rag.retrieval.condition_targets import WEAPON_TARGETS, compact_target


_ATTRIBUTES = {
    "力量": "力量", "力气": "力量", "力": "力量",
    "灵巧": "灵巧", "敏捷": "灵巧", "敏": "灵巧",
    "智力": "智力", "智": "智力", "信仰": "信仰", "信": "信仰",
    "感应": "感应", "感": "感应",
}
_NAME = "|".join(_ATTRIBUTES)
_POINTS = r"(?:[0-9]+|[零〇一二两三四五六七八九十百千]+)"
_PAIR = re.compile(
    rf"({_NAME})\s*[:：]?\s*({_POINTS})\s*点?|({_POINTS})\s*点?\s*({_NAME})"
)
_JOIN = re.compile(r"[\s，,、]*(?:和|与|及|且|并且)?\s*")
_WIELD = re.compile(
    r"(?P<scope>(?:(?:本体|原版|黄金树幽影|dlc|pve|pvp)\s*)*)"
    r"(?:请问\s*)?(?:我(?:的)?\s*)?(?:目前|现在|当前)?\s*(?:只有|有)?\s*"
    r"(?P<stats>.+?)[\s，,、]*(?:能|可以)\s*(?:使用|装备|拿起|拿|用)"
    r"\s*(?:的|哪些|什么|哪几把)?\s*(?P<target>.+?)(?:都?有哪些|有哪几把)?[？?。 ]*"
)


def weapon_requirement_text(text: str) -> str:
    """只改写完整的能力值列表，其他比较、加成和强化仍由原解析器处理。"""
    match = _WIELD.fullmatch(text)
    if not match:
        return text
    target = compact_target(match["target"].strip())
    if target not in WEAPON_TARGETS and target not in {"武器", "盾牌", "盾"}:
        return text
    stats = match["stats"]
    limits = {}
    start = 0
    for pair in _PAIR.finditer(stats):
        if not _JOIN.fullmatch(stats[start:pair.start()]):
            return text
        field = _ATTRIBUTES[pair[1] or pair[4]]
        if field in limits:
            return text
        limits[field] = pair[2] or pair[3]
        start = pair.end()
    if not limits or stats[start:].strip():
        return text
    bounds = "且".join(f"{field}需求不超过{points}" for field, points in limits.items())
    return f"{match['scope']}{bounds} 哪些{target}"

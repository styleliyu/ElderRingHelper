"""Explicit weapon configuration qualifiers and measurable status-build requests."""
from __future__ import annotations

import re
from dataclasses import dataclass


_AFFINITIES = {
    "普通": "standard", "标准": "standard", "厚重": "heavy", "锋利": "keen", "优质": "quality",
    "火焰": "fire", "焰术": "flame_art", "雷电": "lightning", "神圣": "sacred", "魔力": "magic",
    "寒冷": "cold", "毒": "poison", "血": "blood", "神秘": "occult",
}
_CN = "|".join(_AFFINITIES)
_EN = "|".join(value.replace("_", " ") for value in dict.fromkeys(_AFFINITIES.values()))
_AFFINITY = re.compile(
    rf"(?P<cn>{_CN})\s*质变|质变(?:为|是|成|[:：])\s*(?P<after>{_CN})|"
    rf"\b(?P<en>{_EN})\s+(?:affinity|infusion)\b", re.I,
)
_LEVEL = re.compile(
    r"(?:强化(?:等级)?(?:到|为|至)?\s*\+?\s*|\bupgrade level\s*\+?|(?<!\S)\+)(?P<n>[0-9]{1,3})(?![\d.])(?:级)?"
    r"|未强化|不强化|\bunupgraded\b", re.I,
)
_STATUS = r"(?:出血|流血|冻伤|冰冻|中毒|猩红腐败|催眠|睡眠|发狂|癫狂|死诞)"
_BUILD = re.compile(rf"({_STATUS})流(?:派)?(?:的)?(?=武器|盾牌)")
_INNATE = re.compile(rf"自带({_STATUS})(?:积累)?(?=的|[，,、 ]|武器|$)")
_NEGATED = re.compile(r"(?:不|无|不能|不是|不要|没有|排除|无需|\bnot|\bwithout)\s*$", re.I)


@dataclass(frozen=True, slots=True)
class EquipmentTerms:
    text: str
    selected: dict[str, str | int]
    applied: tuple[dict[str, str], ...]
    issues: tuple[str, ...]
    notices: tuple[str, ...]


def equipment_terms(text: str, ignored: tuple[str, ...]) -> EquipmentTerms:
    """Read qualifiers before numeric parsing, preserving explicit unknowns as issues."""
    selected: dict[str, str | int] = {}
    applied = []
    issues = []
    notices = []
    if _BUILD.search(text):
        text = _BUILD.sub(r"\1积累>0的", text)
        notices.append("按该异常积累大于 0 的已知配置筛选，未判断流派强度。")
    if _INNATE.search(text):
        text = _INNATE.sub(r"普通质变 未强化 \1积累>0", text)
        notices.append("自带效果只核对普通质变且未强化的配置。")
    if not re.search(r"质变|强化|\b(?:affinity|infusion|unupgraded|upgrade level)\b", text, re.I):
        return EquipmentTerms(text, selected, (), (), tuple(notices))
    for pattern, key, token in ((_AFFINITY, "affinity", "equipment:affinity"),
                                (_LEVEL, "upgrade_level", "equipment:level")):
        for match in pattern.finditer(text):
            if token in ignored:
                continue
            if _NEGATED.search(text[:match.start()]):
                issues.append("暂不支持排除特定质变或强化等级，请改为明确指定一个配置。")
                continue
            if key == "affinity":
                value = (_AFFINITIES[match["cn"] or match["after"]] if not match["en"]
                         else match["en"].casefold().replace(" ", "_"))
            else:
                value = int(match["n"] or 0)
            if key in selected:
                if selected[key] != value:
                    issues.append("请指定一个质变和一个强化等级，各配置分别查询。")
            else:
                selected[key] = value
                applied.append({"id": token, "label": match[0]})
        text = pattern.sub(" ", text)
    if re.search(r"质变(?:为|成|是)|[^可不无能]质变|强化(?:等级)?(?:到|至|为)?\s*(?:[><=+≤≥\d]|至少|不超过)"
                 r"|\b(?:affinity|infusion|upgrade level)\b", text, re.I):
        issues.append("无法确认质变或强化等级，请使用明确配置，如「厚重质变 强化+12」。")
    return EquipmentTerms(text, selected, tuple(applied), tuple(issues), tuple(notices))

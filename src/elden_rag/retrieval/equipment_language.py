"""Explicit weapon configuration qualifiers and measurable status-build requests."""
from __future__ import annotations

import re
from collections.abc import Callable, Collection
from dataclasses import dataclass

from elden_rag.retrieval.condition_language import CHINESE_UPGRADE
from elden_rag.retrieval.condition_vocabulary import (
    ENGLISH_STATUSES,
    adjacent_english_equipment,
    condition_residue,
    has_english_target,
    starts_class_name,
    starts_english_comparison,
)
from elden_rag.retrieval.scaling_language import scaling_spans, scaling_terms


_AFFINITIES = {
    "普通": "standard", "标准": "standard", "厚重": "heavy", "锋利": "keen", "优质": "quality",
    "火焰": "fire", "焰术": "flame_art", "雷电": "lightning", "神圣": "sacred", "魔力": "magic",
    "寒冷": "cold", "毒": "poison", "血": "blood", "神秘": "occult",
}
_CN = "|".join(_AFFINITIES)
_EN = "|".join(value.replace("_", " ") for value in dict.fromkeys(_AFFINITIES.values()))
_AFFINITY = re.compile(
    rf"(?P<cn>{_CN})\s*质变|质变\s*(?:为|是|成|[:：])\s*(?P<after>{_CN})|"
    rf"\b(?P<en>{_EN})[ -](?:affinity|infusion|infused)\b|\binfused with (?P<infused>{_EN})\b", re.I,
)
_BARE_AFFINITY = re.compile(rf"(?P<cn>{_CN})|\b(?P<en>{_EN})\b(?! (?:loss|build[ -]?up)\b)", re.I)
_LEVEL = re.compile(
    r"(?:强化\s*(?:等级)?\s*(?:到|为|至|[:：])?\s*\+?"
    r"|\b(?:upgrade level|upgraded? to(?: level)?)\s*:?\s*\+?)\s*"
    r"(?P<n>[0-9]{1,3})(?![\d.])(?:\s*级)?|未强化|不强化|\bunupgraded\b", re.I,
)
_MAX_LEVEL = re.compile(
    r"(?:在\s*)?(?:满强化|强化(?:等级)?(?:到|至|为)?(?:满级|最高级?|满|顶)|最高强化(?:等级)?+)"
    r"(?!是多少|是几|多少|几级)(?:之后|时|后|下|的情况下)?"
    r"|\b(?:when )?(?:fully[ -]upgraded|max(?:imum)?[ -]upgrades?(?: level)?+"
    r"|upgraded? to max(?:imum)?(?: level)?)\b(?! of\b)", re.I,
)
_FRAMED_LEVEL = re.compile(rf"(?:在\s*)?(?:{_LEVEL.pattern})(?:之后|时|后)?", re.I)
_SCALING_MAX = re.compile(
    rf"{_MAX_LEVEL.pattern}|(?:在\s*)?(?:满级|满强(?!化)|升满)(?:之后|时|后|下)?"
    r"|\b(?:when )?(?:max(?:imum)?[ -]level|maxed(?:[ -]out)?)\b", re.I,
)
_PLUS = re.compile(r"(?<![\d.+])\+\s*(?P<n>[0-9]{1,3})(?![\d.])(?:\s*级)?")
_LEVEL_RANGE = re.compile(r"\s*(?:或(?:者)?|和|到|至|~|-|or\b|to\b)\s*\+?\s*[零〇一二两三四五六七八九十百\d]", re.I)
_BONUS = re.compile(r"(?:点|力量|灵巧|智力|信仰|感应|攻击力|防御力|[a-z]+\s+(?:bonus|buff)\b)", re.I)
_EN_BONUS = re.compile(r"(?:str|strength|dex|dexterity|int|intelligence|fai|fth|faith|arc|arcane|hp|fp|stamina)\b", re.I)
_STATUS = r"(?:出血|流血|冻伤|冰冻|中毒|猩红腐败|催眠|睡眠|发狂|癫狂|死诞)"
_BUILD = re.compile(
    rf"(?:适合(?:玩|走)?|用于|玩|走)?({_STATUS})流(?:派)?(?:的|(?:可以|能)?用(?:什么|哪[些种个]))?"
)
_INNATE = re.compile(
    rf"(不|没有)?(?:自带|天生带有?|原生带有?)({_STATUS})(?!(?:积累|累积)?(?:抗性|耐性|伤害|免疫))(?:积累|累积)?"
)
_THRESHOLD = re.compile(
    r"\s*(?:[<>≤≥=0-9]|别超过|不要超过|不能超过|不超过|最多|不低于|不小于|不高于|不大于|至少|最少|"
    r"至多|小于|低于|大于|高于|等于|超过|不到|不足|少于|多于|介于)",
)
_EN_STATUS = "|".join(map(re.escape, ENGLISH_STATUSES))
_STATUS_END = r"\b(?![ -](?:resistance|resist|immunity|defen[cs]e|damage)\b)"
_EN_BUILD = re.compile(
    rf"\b(?:(?:suitable|ideal|good) for |works? with |to use in )?(?:an? )?({_EN_STATUS}) builds?\b(?![ -]?up\b)",
    re.I,
)
_EN_INNATE = re.compile(
    rf"\b(without )?(?:innate|native|intrinsic|inherent|naturally (?:causes?|inflicts?)) "
    rf"({_EN_STATUS})(?: build[ -]?up)?(?: of)?{_STATUS_END}", re.I,
)
_EN_EXCLUDE = re.compile(
    rf"\b(without|do not (?:cause|inflict)|exclude|excluding) ({_EN_STATUS})(?: build[ -]?up)?{_STATUS_END}",
    re.I,
)
_COUNTER = re.compile(
    r"(?:克制|对付|应对|针对|防御|防止|免疫|抵挡|对抗|抵抗|防|抗|不|不适合|\bagainst|\bcounter(?:ing)?|\bwithout|\bnot)\s*$",
    re.I,
)
_NEGATED = re.compile(r"(?:不|无|不能|不是|不要|没有|排除|无需|\bnot|\bwithout)\s*$", re.I)


@dataclass(frozen=True, slots=True)
class EquipmentTerms:
    text: str
    selected: dict[str, str | int]
    applied: tuple[dict[str, str], ...]
    issues: tuple[str, ...]
    notices: tuple[str, ...]
    notices_en: tuple[str, ...]


def form_affinity(form_id: str | None) -> str | None:
    """Only canonical keys or documented aliases from an actual affinity form."""
    if not isinstance(form_id, str) or not form_id.startswith("affinity:"):
        return None
    key = form_id.removeprefix("affinity:")
    return key if key in _AFFINITIES.values() else _AFFINITIES.get(key)


def equipment_spans(text: str) -> tuple[tuple[int, int], ...]:
    patterns = (_EN_BUILD, _EN_INNATE, _EN_EXCLUDE, _BUILD, _INNATE, _AFFINITY, _MAX_LEVEL, CHINESE_UPGRADE)
    return scaling_spans(text) + tuple(match.span() for pattern in patterns for match in pattern.finditer(text))


def _status_terms(text: str, targets: tuple[str, ...], *, named_weapon: bool) -> str:
    def build(match: re.Match[str]) -> str:
        before = match.string[:match.start()]
        if _COUNTER.search(before):
            return match[0]
        if match.re is _EN_BUILD:
            return ENGLISH_STATUSES[match[1].casefold()] + "积累>0"
        after = match.string[match.end():].lstrip(" ，,")
        clauses = re.split(r"[，,、；;]", match.string)
        framed = len(clauses) > 1 and any(
            clause.strip(" ?？。").startswith(targets) or clause.strip(" ?？。").endswith(targets) for clause in clauses
        )
        if after.startswith(targets) or before.rstrip(" ，,").endswith(targets) or framed:
            return match[1] + "积累>0 "
        return match[0]

    def exclude(match: re.Match[str]) -> str:
        mode = "排除" if match[1].casefold().startswith("exclu") else "不带"
        return mode + ENGLISH_STATUSES[match[2].casefold()]

    english_target = has_english_target(text, targets)
    if english_target:
        text = _EN_BUILD.sub(build, text)
    if english_target or named_weapon:
        text = _EN_INNATE.sub(lambda m: ("不自带" if m[1] else "自带") + ENGLISH_STATUSES[m[2].casefold()], text)
        text = _EN_EXCLUDE.sub(exclude, text)
    return _BUILD.sub(build, text)


def _bonus(after: str) -> bool:
    """A following stat with its own bound is not a bonus, e.g. '+12 DEX below 20'."""
    stat = _BONUS.match(after) or _EN_BONUS.match(after)
    if stat is None:
        return False
    tail = re.sub(r"^\s*(?:需求|要求|requirements?\b)", "", after[stat.end():], flags=re.I)
    return not (_THRESHOLD.match(tail) or starts_english_comparison(tail))


def has_upgrade_request(text: str) -> bool:
    return bool(_LEVEL.search(text) or _MAX_LEVEL.search(text) or CHINESE_UPGRADE.search(text) or any(
        not _bonus(text[m.end():].lstrip()) for m in _PLUS.finditer(text)
    ))


def _affinity_slots(text: str) -> tuple[re.Match[str], ...]:
    explicit = tuple(_AFFINITY.finditer(text))
    bare = tuple(m for m in _BARE_AFFINITY.finditer(text)
                 if not (m["en"] and starts_class_name(text, m.start()))
                 and not (m["cn"] == "血" and text[:m.start()].endswith(("出", "流", "回", "吸")))
                 and not (m["cn"] == "毒" and text[:m.start()].endswith("中"))
                 and not any(e.start() <= m.start() < e.end() for e in explicit))
    return tuple(sorted((*explicit, *bare), key=lambda m: m.start()))


def _masked_affinities(text: str, slots: tuple[re.Match[str], ...]) -> str:
    frame = list(text)
    for i, slot in enumerate(slots):
        start, end = slot.span()
        if i and re.fullmatch(r"\s*(?:或者?|和|与|及|and|or|[/、,，])\s*", text[slots[i - 1].end():start], re.I):
            start = slots[i - 1].end()
        if text.startswith("的", end):
            end += 1
        frame[start:end] = " " * (end - start)
    return "".join(frame)


def weapon_title_frame(text: str, starts: Collection[int]) -> str | None:
    """Preserve title offsets while isolating the short-name slot next to an upgrade."""
    slots = _affinity_slots(text)
    if any(q.re is _BARE_AFFINITY and q.end() in starts for q in slots):
        # A modifier glued to an embedded long name may be part of a different title.
        return None
    frame = _masked_affinities(text, slots)
    frame = CHINESE_UPGRADE.sub(lambda m: m[1] + "0".ljust(len(m[2])), frame)
    for pattern in (_MAX_LEVEL, _LEVEL):
        frame = pattern.sub(lambda m: "+0".ljust(len(m[0])), frame)
    return frame


def guide_upgrade_shorthand(text: str) -> str:
    """Keep an explicit upgrade request when a guide has no index of the named weapons."""
    if "+" not in text or _LEVEL.search(text):
        return text
    levels = tuple(_PLUS.finditer(text))
    slots = _affinity_slots(text)
    if len(levels) != 1 or len(slots) != 1:
        return text
    level, slot = levels[0], slots[0]
    if _bonus(text[level.end():].lstrip()):
        return text
    if slot.re is _BARE_AFFINITY and (
        slot.start() and not text[slot.start() - 1].isspace()
        or slot.end() < len(text) and not text[slot.end()].isspace()
    ):
        return text
    title = _PLUS.sub(" ", _masked_affinities(text, slots)).strip()
    if (not re.fullmatch(r"[\u3400-\u9fff]{2,12}|[a-z][a-z'’-]*(?:\s+[a-z][a-z'’-]*){0,3}", title, re.I)
            or re.search(r"护符|防具|套装|盔甲|存档|加成|伤害|攻击|防御|抗性|提升|积累|"
                         r"\b(?:talisman|armou?r|save|bonus|damage|attacks?|defen[cs]e|resistance|boost)\b", title, re.I)):
        return text
    return text[:level.start()] + "强化" + text[level.start():]


def _affinity_shorthand(
    text: str, targets: tuple[str, ...], subject_of: Callable[[str], str], *, named_weapon: bool,
) -> str:
    """Expand a complete configuration phrase after the planner has removed verified names."""
    if not has_upgrade_request(text):
        return text
    slots = _affinity_slots(text)
    bare = [m for m in slots if m.re is _BARE_AFFINITY]
    if not bare:
        return text

    def subject_in(frame: str) -> str:
        for pattern in (_MAX_LEVEL, _LEVEL, _PLUS):
            frame = pattern.sub(" ", frame)
        return subject_of(frame).strip(" 的")

    frame = _masked_affinities(text, slots)
    subject = subject_in(frame)
    # A complete class request can precede a separate visual description.
    delimiter = re.search(r"[,，;；]", text)
    if (not named_weapon and subject not in targets and delimiter and delimiter.start() >= slots[-1].end()
            and has_upgrade_request(text[:delimiter.start()])):
        subject = subject_in(frame[:delimiter.start()])
    if not ((named_weapon and not subject) or subject in targets):
        return text
    for match in reversed(bare):
        suffix = "质变 " if match["cn"] else " affinity "
        text = text[:match.end()] + suffix + text[match.end():].removeprefix("的")
    return text


def _upgrade_shorthand(text: str, targets: tuple[str, ...], *, supplied: bool) -> str:
    """Expand an adjacent +level without consuming bonuses or explicit upgrades."""
    explicit = {match.start("n") for match in _LEVEL.finditer(text)}

    def expand(match: re.Match[str]) -> str:
        after = match.string[match.end():].lstrip()
        if match.start("n") in explicit or _bonus(after):
            return match[0]
        before = re.sub(r"\s+(?:at|is|are)$", "", match.string[:match.start()].rstrip(" ,，"), flags=re.I)
        noun = re.split(r"[\s,，的]", before)[-1]
        if (noun in targets or after.startswith(targets) or adjacent_english_equipment(before, after, targets)
                or (supplied and re.search(r"(?:^\s*(?:请问|请查|查询|看看|is)?|\bat|在)\s*$", match.string[:match.start()], re.I))
                or _AFFINITY.match(after) or any(m.end() == len(before) for m in _AFFINITY.finditer(before))):
            return "强化+" + match["n"]
        return match[0]

    return _PLUS.sub(expand, text)


def equipment_terms(
    text: str, ignored: tuple[str, ...], *, weapon_targets: Collection[str] = (), named_weapon: bool = False,
    subject_of: Callable[[str], str] = condition_residue,
) -> EquipmentTerms:
    """Read qualifiers before numeric parsing, preserving explicit unknowns as issues."""
    selected: dict[str, str | int] = {}
    applied = []
    issues = []
    notices = []
    notices_en = []
    targets = ("武器", "盾牌", *weapon_targets)
    normalized = _status_terms(text, targets, named_weapon=named_weapon)
    if normalized.count("积累>0") > text.count("积累>0"):
        notices.append("按该异常积累大于 0 的已知配置筛选，未判断流派强度。")
        notices_en.append("Only recorded configurations with positive status buildup are included. Build strength is not rated.")
    text = normalized
    if _INNATE.search(text):
        def innate(match: re.Match[str]) -> str:
            if match[1]:
                return f"普通质变 未强化 不带{match[2]}积累"
            suffix = text[match.end():]
            comparison = "" if _THRESHOLD.match(suffix) or starts_english_comparison(suffix) else ">0"
            return f"普通质变 未强化 {match[2]}积累{comparison}"

        text = _INNATE.sub(innate, text)
        notices.append("自带效果只核对普通质变且未强化的配置。")
        notices_en.append("Innate effects are checked only at +0 with Standard affinity.")
    scaling = scaling_terms(text, ignored)
    has_scaling = scaling.text != text
    text = scaling.text
    max_level = _SCALING_MAX if has_scaling else _MAX_LEVEL
    exact_level = _FRAMED_LEVEL if has_scaling or named_weapon else _LEVEL
    selected.update(scaling.selected)
    applied.extend(scaling.applied)
    issues.extend(scaling.issues)
    if not selected and not max_level.search(text) and not re.search(
        r"质变|强化|\+|\b(?:affinity|infusion|infused|unupgraded|upgrade level|upgraded? to)\b", text, re.I,
    ):
        return EquipmentTerms(text, selected, (), tuple(issues), tuple(notices), tuple(notices_en))
    text = _affinity_shorthand(text, targets, subject_of, named_weapon=named_weapon)
    if "+" in text:
        text = _upgrade_shorthand(text, targets, supplied=has_scaling or named_weapon)
    for pattern, key, token in ((_AFFINITY, "affinity", "equipment:affinity"),
                                (max_level, "upgrade_level", "equipment:level"),
                                (exact_level, "upgrade_level", "equipment:level")):
        for match in pattern.finditer(text):
            if token in ignored:
                continue
            if _NEGATED.search(text[:match.start()]):
                issues.append("暂不支持排除特定质变或强化等级，请改为明确指定一个配置。")
                continue
            if key == "affinity":
                english = match["en"] or match["infused"]
                value = english.casefold().replace(" ", "_") if english else _AFFINITIES[match["cn"] or match["after"]]
            else:
                if _LEVEL_RANGE.match(text, match.end()) or (
                    pattern is max_level and re.match(r"\s*\+?\d", text[match.end():])
                ):
                    issues.append("请指定一个强化等级，各配置分别查询。")
                value = "max" if pattern is max_level else int(match["n"] or 0)
            if key in selected:
                if selected[key] != value:
                    issues.append("请指定一个质变和一个强化等级，各配置分别查询。")
            else:
                selected[key] = value
                if value == "max":
                    applied.append({"id": token, "label": "已收录最高强化等级",
                                    "label_en": "Highest recorded upgrade level"})
                else:
                    applied.append({"id": token, "label": match[0]})
        text = pattern.sub(" ", text)
    if (named_weapon or "affinity" in selected) and "upgrade_level" in selected and any(
        not _bonus(text[m.end():].lstrip()) for m in _PLUS.finditer(text)
    ):
        issues.append("请指定一个强化等级，各配置分别查询。")
    if re.search(r"质变(?:为|成|是)|[^可不无能]质变|强化(?:等级)?(?:到|至|为)?\s*(?:[><=+≤≥\d]|至少|不超过)"
                 r"|\b(?:affinity|infusion|infused|(?<!max )(?<!maximum )upgrade level|upgraded? to)\b", text, re.I):
        issues.append("无法确认质变或强化等级，请使用明确配置，如「厚重质变 强化+12」。")
    if selected:
        text = re.sub(r"在\s+(?:(?:并且|且|和|及)\s+)?(?:时|下|的情况下)", " ", text)
        if has_scaling:
            text = re.sub(r"\band\b", "和", text, flags=re.I)
    return EquipmentTerms(text, selected, tuple(applied), tuple(issues), tuple(notices), tuple(notices_en))

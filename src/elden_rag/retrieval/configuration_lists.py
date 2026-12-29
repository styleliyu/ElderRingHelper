"""Explicit Chinese exclusions over the two coordinates of one weapon row."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import re

from elden_rag.retrieval.condition_targets import WEAPON_TARGETS


AFFINITY_NAMES = {
    "普通": "standard", "标准": "standard", "厚重": "heavy", "锋利": "keen", "优质": "quality",
    "火焰": "fire", "焰术": "flame_art", "雷电": "lightning", "神圣": "sacred", "魔力": "magic",
    "寒冷": "cold", "毒": "poison", "血": "blood", "神秘": "occult",
}
UPGRADE_NUMBER = r"[0-9]{1,3}(?!\d|\.\d|\s*%)"
UPGRADE_RANGE_SEPARATOR = r"(?:到|至(?!少|多)|[~～—–-])"
NEGATED = re.compile(
    r"(?:不|无|非|别|不能|不想要?|不要|没有|排除|去掉|除了|无需|不需要|不可以|不是|并非|\bnot|\bwithout)"
    r"(?:用|选|带|做|进行|是)?[\s（(]*$", re.I,
)
CONFIGURATION_EXCLUSION_KEYS = frozenset({
    "excluded_affinity", "excluded_upgrade_level", "excluded_affinities", "excluded_upgrade_levels",
})
EXCLUSION_HINT = "请写明要排除的质变或强化等级，如「排除厚重和锋利质变」「排除强化+10、+12」「排除强化+10到+12」。"
_RANGE_HINT = "请从低到高写明排除区间的两个强化等级，如「排除强化+10到+12」（含两端）。"
_AFFINITY_TOKEN = "equipment:exclude_affinity"
_LEVEL_TOKEN = "equipment:exclude_level"
_NAME = "(?:" + "|".join(AFFINITY_NAMES) + ")"
_ACTION = r"(?:排除掉?|不要选?|不想要|别选|去掉|不考虑|除去)"
_SUFFIX = r"(?:除外|(?:不要|排除|不考虑)(?=\s*(?:$|[，,；;。！？?])))"
_JOIN = r"\s*(?:和|与|及|以及|、)\s*"
_LEVEL_PREFIX = r"强化\s*(?:等级\s*)?"
_VALUE = rf"{UPGRADE_NUMBER}(?:\s*级)?"
_BOUND = rf"(?:\+\s*)?{_VALUE}"
_RANGE_END = rf"(?:\s*{UPGRADE_RANGE_SEPARATOR}\s*(?:{_LEVEL_PREFIX})?{_BOUND})?"
_EXPLICIT_LEVEL = rf"(?:未强化|{_LEVEL_PREFIX}(?:[为:：]\s*)?{_BOUND}){_RANGE_END}"
_NEXT_LEVEL = rf"(?:{_EXPLICIT_LEVEL}|\+\s*{_VALUE}{_RANGE_END})"


def _pattern(join: str) -> re.Pattern[str]:
    # A shared 质变 must terminate the list. Only an explicit 强化 can bind
    # subsequent +N terms, so bare numbers and stat bonuses are never inherited.
    return re.compile(
        rf"(?:(?P<action>{_ACTION})\s*)?"
        rf"(?:(?P<affinities>(?:{_NAME}(?:\s*质变)?{join})*{_NAME}\s*质变"
        rf"|质变\s*(?:为|是|成|[:：])\s*{_NAME}(?:{join}{_NAME})*)"
        rf"|(?P<levels>{_EXPLICIT_LEVEL}(?:{join}{_NEXT_LEVEL})*))"
        rf"(?(action)|\s*{_SUFFIX})"
    )


_EXCLUSION = _pattern(_JOIN)
# The mention resolver receives a copy in which punctuation became spaces.
_PROTECTED = _pattern(rf"(?:{_JOIN}|\s+)")
_OTHER_AXIS = rf"(?:{_NAME}\s*质变|质变|未?强化|满强化|\+\s*\d)"
_BEFORE = re.compile(
    rf"(?:或(?:者|是)?|要么|不必|未|不应|不该|别再|(?:{_OTHER_AXIS}|{_NAME})\s*(?:和|与|及|、|/))[\s（(]*$"
)
_AFTER = re.compile(
    rf"[\s）)]*(?:或(?:者|是)?|要么|二选一|除外|及?[以之][上下内外前后]|左右|附近|往[上下]|点|过的|能力"
    rf"|[、%％<>=≤≥/|+]|{UPGRADE_RANGE_SEPARATOR}|至多|至少"
    rf"|(?:的|和|与|及|以及|且|并且)?\s*{_OTHER_AXIS}"
    rf"|(?:和|与|及|以及)\s*(?:{_NAME}|未知|不明|其他|[零〇一二两三四五六七八九十百\d+]))"
)
_UNRESOLVED = re.compile(
    rf"(?:{_ACTION}|非(?!常)|并非|不是|不用|不选|除了)\s*(?:[+＋]\s*\d|(?:未|满|不)?强化|质变"
    rf"|{_NAME}\s*(?:和|与|及|以及|、|或|/|[,，])\s*{_NAME}"
    r"|(?:(?!的|需求|积累|补正)[\u3400-\u9fff、\s/|]){1,32}质变)"
    rf"|(?:{_NAME}(?:{_JOIN}{_NAME})+|质变|强化\s*[+＋]?\s*\d+)\s*除外"
)
_INDEPENDENT = re.compile(
    rf"(?:{_ACTION}|[^，,、;；]{{0,6}}(?:需求|要求|上限|消耗|积累|补正|重量|至少|至多|超过|[高低大小等]于|[<>≤≥=]))"
)
_END = re.compile(r"(?:$|[，,；;。？！!?（）()]|的|且|并|但|也|同时|和|与|及|以及)")


def exclusion_spans(text: str) -> tuple[tuple[int, int], ...]:
    return tuple(match.span() for match in _PROTECTED.finditer(text))


def _expand_levels(text: str) -> list[int]:
    # Only the exclusion grammar reaches here. A list join never fills in
    # intermediate levels between two independent exclusions.
    levels = []
    for part in re.split(_JOIN, text):
        bounds = [0 if n == "未强化" else int(n) for n in re.findall(r"未强化|[0-9]+", part)]
        if any(level > 25 for level in bounds):
            raise ValueError("请指定原版强化等级（+0 至 +25）。")
        if len(bounds) == 1:
            levels.append(bounds[0])
        elif len(bounds) == 2 and bounds[0] < bounds[1]:
            levels.extend(range(bounds[0], bounds[1] + 1))
        else:
            raise ValueError(_RANGE_HINT)
    return levels


def _level_label(levels: tuple[int, ...]) -> str:
    runs: list[tuple[int, int]] = []
    for level in levels:
        if runs and level == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], level)
        else:
            runs.append((level, level))
    return "、".join(f"+{low}至+{high}" if low != high else f"+{low}" for low, high in runs)


@dataclass(frozen=True, slots=True)
class ExclusionLists:
    text: str
    affinities: dict[str, str]
    levels: tuple[int, ...]
    issues: tuple[str, ...]

    @property
    def selected(self) -> dict[str, str | int]:
        # Keep the single-value contract and the shared scalar-only selection type.
        selected: dict[str, str | int] = {}
        if len(self.affinities) == 1:
            selected["excluded_affinity"] = next(iter(self.affinities))
        elif self.affinities:
            selected["excluded_affinities"] = ",".join(self.affinities)
        if len(self.levels) == 1:
            selected["excluded_upgrade_level"] = self.levels[0]
        elif self.levels:
            selected["excluded_upgrade_levels"] = ",".join(map(str, self.levels))
        return selected

    @property
    def applied(self) -> list[dict[str, str]]:
        chips = []
        if self.affinities:
            names = "、".join(self.affinities.values())
            chips.append({"id": _AFFINITY_TOKEN, "label": f"排除{names}质变"})
        if self.levels:
            chips.append({"id": _LEVEL_TOKEN, "label": f"排除强化{_level_label(self.levels)}"})
        return chips

    def conflicts(self, selected: Mapping[str, str | int]) -> tuple[str, ...]:
        issues = []
        if selected.get("affinity") in self.affinities:
            issues.append("同一质变不能同时指定和排除，请调整其中一项。")
        level = selected.get("upgrade_level")
        if level in self.levels:
            issues.append("同一强化等级不能同时指定和排除，请调整其中一项。")
        if (self.affinities or self.levels) and type(level) is int and level > 25:
            issues.append("请指定原版强化等级（+0 至 +25）。")
        if level == "max" and 25 in self.levels and (
            10 in self.levels or "standard" in self.affinities or selected.get("affinity", "standard") != "standard"
        ):
            issues.append("已排除所有可能的满强化配置，请调整质变或强化等级。")
        if len(self.affinities) == len(set(AFFINITY_NAMES.values())) or len(self.levels) == 26:
            issues.append("已排除全部原版配置，请至少保留一种质变和一个强化等级。")
        return tuple(issues)


def configuration_exclusions(
    text: str, ignored: tuple[str, ...], *, is_bonus: Callable[[str], bool],
) -> ExclusionLists:
    affinities: dict[str, str] = {}
    levels: dict[int, None] = {}
    issues = []

    def collect(match: re.Match[str]) -> str:
        names = match["affinities"]
        before, after = text[:match.start()], text[match.end():]
        same_axis = rf"(?:{_NAME}(?=\s*(?:质变|[,，、。]|$))|质变)" if names else r"(?:未?强化|[+\d])"
        continuation = re.match(_JOIN, after)
        # In 质变为… the last name has no trailing marker. 血量, for
        # example, cannot establish 血 as a second excluded affinity.
        tail = after.lstrip()
        check_tail = names.startswith("质变") and match["action"] if names else not _INDEPENDENT.match(tail)
        incomplete = check_tail and not _END.match(tail) and not tail.startswith(("武器", *WEAPON_TARGETS))
        if (NEGATED.search(before) or _BEFORE.search(before) or _AFTER.match(after)
                or incomplete
                or continuation and not _INDEPENDENT.match(after, continuation.end())
                or not match["action"] and re.search(rf"(?:和|与|及|、|/|{_NAME}\s*[,，])\s*$", before)
                or re.match(rf"\s*[,，]\s*{same_axis}", after)
                or not names and is_bonus(tail)):
            issues.append(EXCLUSION_HINT)
            return " "
        if names:
            if _AFFINITY_TOKEN not in ignored:
                for name in re.findall(_NAME, names):
                    affinities.setdefault(AFFINITY_NAMES[name], name)
        else:
            try:
                numbers = _expand_levels(match["levels"])
            except ValueError as exc:
                issues.append(str(exc))
                return " "
            if _LEVEL_TOKEN not in ignored:
                levels.update(dict.fromkeys(numbers))
        return " "

    remaining = _EXCLUSION.sub(collect, text)
    if _UNRESOLVED.search(remaining):
        issues.append(EXCLUSION_HINT)
    return ExclusionLists(remaining, affinities, tuple(levels), tuple(dict.fromkeys(issues)))

"""Translate Chinese wielding limits into explicit per-configuration requirements."""
from __future__ import annotations

import re

from elden_rag.retrieval.condition_language import chinese_numbers
from elden_rag.retrieval.condition_targets import WEAPON_TARGETS


_NAMES = {
    "力量": "力量", "力气": "力量", "灵巧": "灵巧", "敏捷": "灵巧",
    "智力": "智力", "信仰": "信仰", "感应": "感应",
}
_SHORT = {"力": "力量", "敏": "灵巧", "智": "智力", "信": "信仰", "感": "感应"}
_NAME = "|".join(_NAMES)
# Do not backtrack from 智力 to 智 and use 力 to start another pair.
_STAT = rf"(?>{_NAME}|[力敏智信感])"
_POINTS = r"(?:[0-9]{1,3}(?![0-9.]|\s*[%％])|[零〇一二两三四五六七八九十百]{1,5})"
_PAIR = rf"(?:{_STAT}\s*(?:(?:[:：]|只有|是|有)\s*)?{_POINTS}(?:\s*点)?|{_POINTS}\s*(?:点\s*)?{_STAT})"
_VALUE = re.compile(rf"(?P<stat>{_STAT})|(?P<points>{_POINTS})")
_JOIN = r"(?:[、，,]\s*)?(?:(?:以及|和|与|及|并且|且)\s*)?"
_WEAPON = re.compile("|".join(sorted(("武器", "盾牌", "盾", *WEAPON_TARGETS), key=len, reverse=True)))
_CLASS = rf"(?:{_WEAPON.pattern})(?:类)?"
_CLASSES = rf"{_CLASS}(?:\s*(?:或者?|和|与|、)\s*{_CLASS})*"
_WHICH = r"(?:都?有哪些|哪些|什么|哪几[把种面]|哪[把种面])"
_USE = r"(?:就?能(?:够)?|就?可以)\s*(?:使用|装备|拿起|拿得动|拿(?!到)|用得了|用(?!来|于|到))"
_STOP = r"(?=$|[\s，,。！!？?；;、]|且|并|但|还|同时|以及)"
_START = r"\s*(?:请问\s*)?"
_PLAYER = (
    r"(?:我(?:的)?\s*(?:目前|现在|当前)?|(?:目前|现在|当前)\s*我?)?\s*(?:只有|有)?\s*"
    rf"(?P<pairs>{_PAIR}(?:\s*{_JOIN}{_PAIR}){{0,4}})"
)
_CLASS_FIRST = re.compile(
    rf"^{_START}(?:{_WHICH})?\s*(?P<subject>{_CLASSES})\s*[，,]?\s*{_PLAYER}"
    rf"\s*[，,]?\s*{_USE}(?:吗|呢)?{_STOP}"
)
_WIELD = re.compile(
    rf"(?:^|(?<=[，,；;])){_START}{_PLAYER}\s*"
    rf"(?:[，,、]?\s*{_USE}\s*(?:的|{_WHICH})?"
    rf"|[，,、]?\s*(?:{_WHICH})?\s*(?P<subject>{_CLASSES})\s*我?都?{_USE}(?:吗|呢)?{_STOP}"
    rf"|的\s*(?P<short>{_CLASSES})(?:都?有哪些)?{_STOP})"
)
_INCOMPLETE = re.compile(
    rf"{_PAIR}.{{0,24}}(?:{_USE}|{_PAIR}\s*的\s*{_CLASS})"
)
_GRIP = re.compile(r"双持|(?:双|两)手(?:共持|握持|持|握|拿|使用|用|能|可以)")
_SHORT_FIELD = re.compile(
    r"(?:^|(?<=[\d\s、，,；;（(和与及且的后时])|(?<=满强化)|(?<=质变))(力敏|智信|[力敏智信感])"
    r"(?=\s*(?:的?(?:属性|能力)?补正|(?:需求|要求|门槛)?\s*(?:不超过|不超|最多|至多|≤|<=)))"
)
_GROUP = rf"(?:智信感|力敏|智信|(?:{_NAME})(?:\s*(?:、|和|与|及|以及)\s*(?:{_NAME})){{0,4}})"
_REQ = r"(?:属性)?(?:需求|要求|门槛)"
_UNKNOWN = re.compile(
    rf"(?:{_GROUP}|(?<![\u3400-\u9fff])[力敏智信感])\s*(?:的?{_REQ}|点数)?\s*"
    r"(?:为|是)?(?:未知|未记录|未收录|不详|不清楚|不确定)"
)
_END = rf"(?=$|[\s，,。！!？?；;、()（）]|的|且|并|但|也|还|同时|以及|和|与|及|{_WEAPON.pattern})"
_ABSENT = re.compile(
    rf"(?:(?:不需要|无需|不要求|不需)\s*(?P<direct>{_GROUP})(?:的?{_REQ})?"
    rf"|(?:没有|无|不要|不能有|不想有|不带|排除有)\s*(?P<before>{_GROUP})的?{_REQ}"
    rf"|(?P<after>{_GROUP})(?:的?{_REQ})?(?:都|均)?(?:不需要|无需|不作要求)"
    rf"|(?P<zero>{_GROUP})的?{_REQ}(?:都|均)?(?:为|是|等于|=)?(?:零|0))"
    rf"{_END}"
)
_CAP = re.compile(
    rf"(?P<fields>{_GROUP})\s*(?:的?{_REQ})?\s*(?:都|均|各自)?\s*"
    rf"(?:(?:上限(?:为|是|[:：])?|最多|至多|不超过?|不能超过|别超过|不要超过|不高于|不大于|≤|<=)"
    rf"\s*(?P<pre>{_POINTS})(?:\s*点)?|(?:在\s*)?(?P<post>{_POINTS})\s*点?\s*(?:及|或)?(?:以下|以内))"
)
_OVER = re.compile(
    rf"(?:排除|不要|别选|去掉)\s*({_NAME}|重量)(?:{_REQ})?\s*(?:超过|大于|高于|>)\s*"
    rf"([0-9]+\.[0-9]+|{_POINTS})(?:\s*点)?{_END}"
)
_NEGATED = re.compile(r"(?:不|未|无|非|别|不是|并非|不能|不要|不想|不需要|没有|排除|除了)\s*$")
_UNCLEAR = "请分别写明每项属性的需求上限，不需要的属性可写成「智力需求等于0」。"


def _limits(fields: str, bound: str) -> str:
    if fields in {"力敏", "智信", "智信感"}:
        names = [_SHORT[letter] for letter in fields]
    else:
        names = [_NAMES[name] for name in re.findall(_NAME, fields)]
    limits = "且".join(name + "需求" + bound for name in names)
    return f"({limits})" if len(names) > 1 else limits


def requirement_terms(text: str, *, named_weapon: bool) -> tuple[str, str]:
    """Bind player points to requirements only in a wielding question or a multi-stat class phrase."""
    issue = ""
    weapon = named_weapon or bool(_WEAPON.search(text))
    if weapon and _UNKNOWN.search(text):
        return text, "无法按未知的属性点数或需求筛选，请写明要核对的数值。"
    if weapon and _GRIP.search(text) and re.search(_PAIR, text):
        return text, "点数筛选只核对武器的原始需求，无法确认双持或双手共持的条件。"

    def wield(match: re.Match[str]) -> str:
        nonlocal issue
        short = match.groupdict().get("short")
        target = match["subject"] or short or ""
        if not target and not named_weapon and not _WEAPON.search(match.string, match.end()):
            return match[0]
        limits = {}
        for pair in re.finditer(_PAIR, match["pairs"]):
            tokens = {m.lastgroup: m[0] for m in _VALUE.finditer(pair[0])}
            name = tokens["stat"]
            field = _NAMES.get(name) or _SHORT[name]
            if field in limits:
                issue = _UNCLEAR
                return match[0]
            limits[field] = tokens["points"]
        if short and len(limits) < 2:
            return match[0]
        bounds = "且".join(f"{key}需求不超过{value}" for key, value in limits.items())
        return (f"({bounds}) " if len(limits) > 1 else bounds + " ") + target

    def requirement(match: re.Match[str]) -> str:
        nonlocal issue
        if _NEGATED.search(match.string[:match.start()]):
            issue = _UNCLEAR
            return match[0]
        if match.re is _OVER:
            if re.match(rf"\s*(?:和|及|与|、|或者?)\s*(?:{_NAME}|重量)", match.string[match.end():]):
                issue = _UNCLEAR
                return match[0]
            return ("重量" if match[1] == "重量" else _NAMES[match[1]] + "需求") + "不超过" + match[2]
        if match.re is _CAP:
            return _limits(match["fields"], "不超过" + (match["pre"] or match["post"]))
        if not match["zero"] and re.match(
            r"\s*(?:的?\s*(?:能力|属性)?(?:补正|加成|增益|成长)|[<>=≤≥\d]|超过|至少|大于|小于|或"
            r"|[、和与及]\s*(?:智|力|敏|信|感))", match.string[match.end():],
        ):
            issue = _UNCLEAR
            return match[0]
        return _limits(next(value for value in match.groups() if value), "等于0")

    expanded = text
    if weapon:
        expanded = _CLASS_FIRST.sub(wield, text)
        expanded = _WIELD.sub(wield, expanded)
        if _INCOMPLETE.search(expanded):
            issue = _UNCLEAR
        expanded = _SHORT_FIELD.sub(lambda m: "和".join(_SHORT[c] for c in m[1]), expanded)
    expanded = _ABSENT.sub(requirement, expanded)
    expanded = _OVER.sub(requirement, expanded)
    expanded = _CAP.sub(requirement, expanded)
    return chinese_numbers(expanded), issue

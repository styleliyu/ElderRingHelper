"""Expand explicit buildup requests before applying equipment qualifiers."""
from __future__ import annotations

import re

from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.retrieval.condition_targets import WEAPON_TARGETS
from elden_rag.retrieval.condition_vocabulary import ENGLISH_STATUSES, has_english_target, starts_english_comparison


_TARGETS = ("武器", "盾牌", *WEAPON_TARGETS)
_STATUSES = tuple(label.removesuffix("积累") for field, label in FIELD_LABELS.items()
                  if field.startswith("status_buildup."))
_CN_ALIASES = {"流血": "出血", "冰冻": "冻伤", "睡眠": "催眠", "癫狂": "发狂"}
_CN = "|".join((*_STATUSES, *_CN_ALIASES))
_EN = "|".join(map(re.escape, ENGLISH_STATUSES))
_BUILDUP = r"(?:积累|累积|累计)(?:值|量)?"
_STATUS = rf"(?:(?:{_CN})(?:\s*{_BUILDUP})?|(?:{_EN})(?:\s+build[ -]?up)?\b)"
_ALL = rf"(?:异常(?:状态)?|状态异常){_BUILDUP}|status(?: effect)? build[ -]?up\b"
_SUBJECT = re.compile(rf"{_CN}|(?:{_EN})\b|{_ALL}", re.I)
_PHRASE = re.compile(
    r"(?:(?P<exclude>(?:排除|不要|别(?=带|附带|含))(?:已知)?(?:会|能)?(?:附带|带|含|造成)?有?的?"
    r"|\b(?:excluding|exclude)(?:\s+those with)?(?:\s+any)?(?:\s+known)?\s+)"
    r"|(?P<absent>没有|无|不(?:会|能)?(?:附带|带|含|造成|引发|施加|产生)有?|不(?=自带|天生带|原生带)"
    r"|\b(?:without|no|zero|neither|(?:do|does)(?: not|n['’]t) (?:cause|inflict|have))\s+)"
    r"|(?P<present>(?<![自生不])(?:附带|带|含)有?|(?<![没不所带])有|(?:会|能)?(?:造成|施加|引发|产生)"
    r"|\b(?:with|have|has|inflicts?|causes?|apply|applies)\s+))"
    r"\s*(?:任何|任意|any\s+)?(?P<known>已知(?:带有?|有)?的?|known\s+)?"
    r"(?P<innate>自带|天生带有?|原生带有?|(?:innate|inherent|intrinsic|native)\s+)?"
    rf"(?:(?P<all>{_ALL})|(?P<first>{_STATUS}))", re.I,
)
_NEXT = re.compile(
    rf"\s*(?P<join>、|以及|和|与|及|或者|或|[,，]\s*(?:and\s+|or\s+)?|(?:and|or|nor)\s+)"
    rf"\s*(?P<item>{_STATUS})", re.I,
)
_BOUND = re.compile(
    r"\s*(?:(?:is|of)\s+|为|是)?(?:[<>≤≥=\d]|不超过|最多|不低于|不小于|不高于|不大于|至少|"
    r"最少|至多|小于|低于|大于|高于|等于|超过|不到|不足|少于|多于|介于)", re.I,
)
_ZERO = re.compile(
    rf"(?:(?P<all>{_ALL})|(?P<field>(?:{_CN})\s*{_BUILDUP}|\b(?:{_EN})\s+build[ -]?up))"
    r"\s*(?:为|是|等于|=|(?:is|of)\s+)\s*(?:零|zero\b|0)(?![.点,]?\d|点[零〇一二两三四五六七八九]|[a-z])", re.I,
)
_TAIL = re.compile(
    r"\s*(?:$|[?？。！!，,、;；()（）.]|的|且|也|以及|和|与|及|或者|或|并|但|而|同时|还|吗|呢"
    r"|(?:and|or|but|nor|with|without|excluding|that|which|at|in|on|for)\b)", re.I,
)
_NEGATED = re.compile(r"(?:不|并非|不是|未|不要|没有|无法|不能|不会|\bnot|\bnever|\bno)\s*$", re.I)
_UNRESOLVED = re.compile(
    r"\s*(?:、|和|与|及|以及|and\s+|nor\s+)\s*"
    rf"(?P<item>毒|腐败|死咒|[\u4e00-\u9fff]{{1,6}}{_BUILDUP}|(?:no )?[a-z]+ build[ -]?up)", re.I,
)
_UNKNOWN = re.compile(
    rf"(?:(?:{_STATUS}|{_ALL})\s*(?:为|是)?(?:未知|未记录|未收录|不详)|"
    rf"\b(?:unknown|unrecorded|missing)\s+(?:{_STATUS}|{_ALL}))", re.I,
)
_UNCLEAR = "无法确认异常积累的限制，请分别写明要保留或排除的异常和数值。"


def _name(value: str) -> str:
    name = re.sub(rf"\s*(?:{_BUILDUP}|build[ -]?up)$", "", value, flags=re.I)
    return ENGLISH_STATUSES.get(name.casefold(), _CN_ALIASES.get(name, name))


def _bounded(text: str, end: int) -> bool:
    return bool(_BOUND.match(text, end) or starts_english_comparison(text[end:]))


def _series(match: re.Match[str]) -> tuple[int, list[str], str]:
    if match["all"]:
        return match.end(), list(_STATUSES), "且"
    text, end = match.string, match.end()
    names = [_name(match["first"])]
    join = "且"
    while more := _NEXT.match(text, end):
        if _bounded(text, more.end()):
            break
        alternative = more["join"].strip(" ,，").casefold() in ("或", "或者", "or")
        connector = "或" if match["present"] and alternative else "且"
        if len(names) > 1 and join != connector:
            return end, [], ""
        join = connector
        names.append(_name(more["item"]))
        end = more.end()
    return end, names, join


def _expand(match: re.Match[str]) -> tuple[int, str, str]:
    text, end = match.string, match.end()
    present = bool(match["present"])
    loose = bool(match["exclude"] or match["known"])
    before = text[:match.start()]
    if _NEGATED.search(before) or (match["innate"] and loose) or (present and match["known"]):
        return end, match[0], _UNCLEAR
    if present and (match["all"] or match["innate"] or before.casefold().endswith("naturally ")):
        return end, match[0], ""
    if _bounded(text, end):
        # Leave thresholds, including innate thresholds, with the numeric parser.
        return end, match[0], "" if present else _UNCLEAR
    end, names, join = _series(match)
    if not names or (match["all"] and re.search(r"除了|除外|\bexcept\b", text, re.I)):
        return end, text[match.start():end], _UNCLEAR
    if not present and (unknown := _UNRESOLVED.match(text, end)):
        if not (_NEXT.match(text, end) or _PHRASE.match(text, unknown.start("item"))):
            return end, text[match.start():end], _UNCLEAR
    if not (_TAIL.match(text, end) or text[end:].lstrip().startswith(_TARGETS)):
        return end, text[match.start():end], "" if present else _UNCLEAR
    if (match["absent"] or "").strip().casefold() == "neither":
        if not re.search(r"\bnor\b", text[match.start():end], re.I):
            return end, text[match.start():end], _UNCLEAR
    if match["innate"]:
        prefix, suffix = "不自带", ""
    elif present:
        prefix, suffix = "", ">0"
    else:
        prefix, suffix = ("排除" if loose else "不带"), ""
    # A shared negation scopes the whole list. An explicit second negation
    # starts its own predicate, so "without A or without B" remains a choice.
    phrase = join.join(prefix + name + "积累" + suffix for name in names)
    if match["present"] == "有" and before.strip() == "请问":
        phrase = "有 " + phrase
    return end, f"({phrase})" if len(names) > 1 else phrase, ""


def status_constraints(text: str, *, named_weapon: bool) -> tuple[str, str]:
    """Return canonical phrases and a clarification for ambiguous negatives."""
    if not _SUBJECT.search(text):
        return text, ""
    text = re.sub(rf"有无(?=(?:自带|天生带)?(?:{_CN}))", "有", text)
    text = _ZERO.sub(lambda m: "无异常积累" if m["all"] else m["field"] + "=0", text)
    result = []
    issue = ""
    previous = 0
    equipment = named_weapon or any(word in text for word in _TARGETS) or has_english_target(text, _TARGETS)
    if equipment and _UNKNOWN.search(text):
        return text, _UNCLEAR
    lead = _PHRASE.match(text.lstrip())
    standalone = bool(lead and not lead["present"])
    for match in _PHRASE.finditer(text):
        if match.start() < previous:
            continue
        if not (equipment or standalone or match["all"] or re.search(rf"{_BUILDUP}|build[ -]?up", match[0], re.I)):
            continue
        end, phrase, warning = _expand(match)
        result.extend((text[previous:match.start()], phrase))
        previous = end
        issue = issue or warning
    if not result:
        return text, ""
    return "".join((*result, text[previous:])), issue

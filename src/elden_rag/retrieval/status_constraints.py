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
_PROHIBITION = r"(?:不允许|不准|不许|不得|不可(?:以)?|严禁|禁止|拒绝|不希望)"
_SHORT_ALL = re.compile(
    rf"(不带|没有|无|不含|不能有|不能带|不附带|不要带?|排除|{_PROHIBITION}(?:有|带有?)?)"
    r"(?:任何|任意)?(?:异常状态|状态异常|异常)(?:效果)?"
    r"(?!的?(?:抗性|耐性|伤害|免疫|恢复|减免|积累|累积|累计))"
    r"(?=$|[，,；;。？！!?]|的|且|并|也|但)"
)
_LIST = rf"(?:{_CN})(?:\s*{_BUILDUP})?(?:\s*(?:、|和|与|及|以及|或(?:者)?)\s*(?:{_CN})(?:\s*{_BUILDUP})?){{0,6}}"
_FRAME = r"(?:^|(?<=[，,；;（(])|但是?|也|同时|并且|且)"
_REQUEST_FRAME = re.compile(
    rf"({_FRAME})\s*(?:既要?|要|必须)(?=(?:有|带有?|附带|不能有|不带|不附带|没有)(?:{_CN}))"
)
_EITHER = re.compile(
    rf"({_FRAME})\s*(?:有|带有?)?((?:{_CN})(?:\s*或者?\s*(?:{_CN})){{1,6}})"
    r"\s*(?:都可以|均可|都行|就可以)(?=$|[\s，,。！？?；;）)]|的|且|并|但|也)"
)
_OPTIONAL = re.compile(
    rf"{_FRAME}\s*(?:"
    rf"(?:可以|允许|不要求|不强制|不介意)(?:不带有?|不附带|没有|不含有?)\s*{_LIST}|"
    rf"(?:不介意|不强制|不一定要|不要求|允许|可以|不(?:用)?排除|(?<=但)能)(?:带有?|附带|有|含有?)\s*{_LIST}"
    rf"|(?:带不带|有无|有|带有?|没有|不带有?)\s*{_LIST}\s*(?:均可|都可以|也可以|都行|也行|都无所谓)"
    rf"|{_LIST}\s*(?:都|均)?(?:不限|可有可无|无所谓))"
    r"(?=$|[\s，,。！？?；;）)]|的|且|并|但|也)(?:但是?)?"
)
_PREFERENCE = re.compile(
    rf"(?:最好|尽量|优先)\s*(?:不带|没有|不要|带有?|附带|有|含有?)\s*(?:{_CN})"
    rf"|{_PROHIBITION}(?:有|带有?|附带)\s*{_LIST}\s*(?:也可以|均可|都行)"
)
_QUANTIFIED = re.compile(
    rf"(?P<items>{_LIST})\s*(?P<scope>全?都|均|一律|至少\s*[1一]\s*[项个种])\s*"
    r"(?:(?P<positive>要有|有|不为[零0]|不等于[零0])|"
    r"(?P<op>至少|至多|不高于|不超过|不低于|不大于|不小于|大于|小于|低于|高于|为|是|等于|[=<>])"
    r"\s*(?P<amount>零|\d+))(?=$|[\s，,。！？?；;（）()]|的|且|并|也|但)"
)
_COUNT = re.compile(
    rf"(?:{_CN})(?:\s*{_BUILDUP})?\s*(?:恰好|刚好|至多|最多|至少|仅有|只有)\s*"
    r"(?:[0-9]+|[零一二两三四五六七八九十]+)\s*[项个种]"
)
_SHARED_VALUE = re.compile(
    rf"(?P<items>{_LIST})\s*(?P<each>全?都|均|一律)?\s*(?:为|是|等于|=)\s*(?P<value>零|\d+(?:\.\d+)?)"
    r"(?=$|[\s，,。！？?；;（）()]|的|且|并|也|但)"
)
_POST_NEGATIVE = re.compile(
    rf"(?P<items>{_LIST}|{_ALL})\s*(?:全?都|均|一律)?\s*"
    r"(?P<negative>不要|排除|不能有|不能带|不可以有|不带|不能附带|没有|为零)"
    r"(?=$|[\s，,。！？?；;（）()]|的|且|并|也|但)"
)
_SUBJECT = re.compile(rf"{_CN}|(?:{_EN})\b|{_ALL}", re.I)
_PHRASE = re.compile(
    r"(?:(?P<exclude>(?:排除|不想要|不想带|不要|别(?=有|带|附带|含))(?:已知)?(?:会|能)?(?:附带|带|含|造成)?有?的?"
    r"|\b(?:excluding|exclude)(?:\s+those with)?(?:\s+any)?(?:\s+known)?\s+)"
    rf"|(?P<absent>{_PROHIBITION}(?:会|能)?(?:附带|附加|带|含|造成|引发|施加|产生)?有?|"
    rf"(?:不|非)(?=(?:{_CN}))|没有|无|不能有|不可以有|不具有|不具备|没(?:附带|带|含)有?|"
    r"不(?:会|能|可以)?(?:附带|附加|带|含|造成|引发|施加|产生)有?|(?:不|没)(?=自带|天生带|原生带)"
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
    r"|强化|满强化|\+\s*\d|重量|力量|灵巧|智力|信仰|感应"
    r"|(?:and|or|but|nor|with|without|excluding|that|which|at|in|on|for)\b)", re.I,
)
_NEGATED = re.compile(
    rf"(?:{_PROHIBITION}|不|并非|不是|未|不要|没|没有|无法|不能|不会|不想|无需|不需要|排除|除了|\bnot|\bnever|\bno)\s*$", re.I,
)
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
    exclusion = (match["exclude"] or "").casefold()
    known = (match["known"] or "").casefold()
    loose = (
        exclusion.startswith("exclu") or known.startswith("known")
        or exclusion.startswith("排除") and "已知" in exclusion + known
    )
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
    if re.match(r"\s*的?\s*(?:抗性|耐性|伤害|免疫|图案|纹路)", text[end:]):
        return end, text[match.start():end], "" if present else _UNCLEAR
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
        prefix, suffix = ("排除已知" if loose else "不带"), ""
    # A shared negation scopes the whole list. An explicit second negation
    # starts its own predicate, so "without A or without B" remains a choice.
    phrase = join.join(prefix + name + "积累" + suffix for name in names)
    if match["present"] == "有" and before.strip() == "请问":
        phrase = "有 " + phrase
    return end, f"({phrase})" if len(names) > 1 else phrase, ""


def status_constraints(text: str, *, named_weapon: bool) -> tuple[str, str]:
    """Return canonical phrases and a clarification for ambiguous negatives."""
    if not (_SUBJECT.search(text) or _SHORT_ALL.search(text)):
        return text, ""
    result = []
    issue = ""
    previous = 0
    equipment = named_weapon or any(word in text for word in _TARGETS) or has_english_target(text, _TARGETS)
    if equipment:
        # An explicitly optional buildup cannot become a hard positive (or
        # negative) on another branch. Preferences need an actual sort policy.
        if _PREFERENCE.search(text):
            return text, _UNCLEAR
        text = _EITHER.sub(r"\1有\2", text)
        text = _OPTIONAL.sub(" ", text)
        text = _REQUEST_FRAME.sub(r"\1", text)
        text = _SHORT_ALL.sub(r"\1异常积累", text)

    text = re.sub(rf"有无(?=(?:自带|天生带)?(?:{_CN}))", "有", text)
    if equipment:
        def quantified(match: re.Match[str]) -> str:
            nonlocal issue
            fields = re.findall(_CN, match["items"])
            if len(fields) < 2:
                return match[0]
            if ("或" in match["items"]
                    or re.search(r"(?:带|有|无|含|不|不要|造成|排除|不是|并非|自带)\s*$", match.string[:match.start()])):
                issue = _UNCLEAR
                return match[0]
            join = "或" if match["scope"].startswith("至少") else "且"
            if match["positive"]:
                bound = "大于0"
            else:
                op = "等于" if match["op"] in ("为", "是") else match["op"]
                bound = op + ("0" if match["amount"] == "零" else match["amount"])
            return "(" + join.join(_name(field) + "积累" + bound for field in fields) + ")"

        # Resolve the quantifier before interpreting the last field's numerical value.
        text = _QUANTIFIED.sub(quantified, text)
        if _COUNT.search(text):
            issue = _UNCLEAR

        def post_negative(match: re.Match[str]) -> str:
            nonlocal issue
            if match.re is _SHARED_VALUE and not match["each"]:
                if not re.search(r"、|和|与|及|或", match["items"]):
                    return match[0]  # Single numeric comparisons belong to the ordinary parser.
                if "或" in match["items"]:
                    issue = _UNCLEAR
                    return match[0]
            if re.search(r"(?:带|有|无|含|不|不要|造成|排除|不是|并非|自带)\s*$", match.string[:match.start()]):
                issue = _UNCLEAR
                return match[0]
            if match.re is _SHARED_VALUE:
                if match["value"] not in ("0", "零"):
                    issue = _UNCLEAR
                    return match[0]
                return "不带" + match["items"]
            prefix = "排除" if match["negative"] in {"不要", "排除"} else "不带"
            return prefix + match["items"]

        # Consume a shared zero before the single-field rewrite can detach
        # the last status from its list (e.g. 出血和中毒积累均为0).
        text = _SHARED_VALUE.sub(post_negative, text)
    text = _ZERO.sub(lambda m: "无异常积累" if m["all"] else m["field"] + "=0", text)
    if equipment:
        text = _POST_NEGATIVE.sub(post_negative, text)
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
        return text, issue
    return "".join((*result, text[previous:])), issue

"""Bind a summoned creature, count and action to the same description."""
from __future__ import annotations

from dataclasses import dataclass
import re

from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.description_target import OBTAIN_QUESTION
from elden_rag.retrieval.route_frames import ACQUISITION, DIRECTIONS, off_topic


_NUMBERS = {n: i for i, n in enumerate("一二三四五六七八九十", 1)}
_NUMBERS.update({n: i for i, n in enumerate("one two three four five six seven eight nine ten".split(), 1)})
_NUMBERS["两"] = 2
_NUMBER = r"[1-9][0-9]?|" + "|".join(n for n in _NUMBERS if n.isascii())
_ZH_COUNT = r"(?P<count>[1-9][0-9]?|[一二两三四五六七八九十])[只名位个]"
_EN_COUNT = rf"(?P<count>{_NUMBER}) "
_ZH_REQUEST_COUNT = rf"(?:{_ZH_COUNT}|(?P<pair>一对))?"
_CALL = r"(?:召唤出?|召来|召出|唤出|叫出)"
_WHICH = r"(?:哪(?:一?[种个款]|些)|什么)"
_ZH_ASHES = rf"{_WHICH}?(?:召唤)?骨灰"
_ZH_END = r"(?:叫什么(?:名字)?|是什么|是哪一?种|有哪些)"
_ZH_QUESTION = re.compile(
    rf"(?:是?{_ZH_ASHES}(?:可以?|会|能够?)?(?:一次)?{_CALL}(?P<after>.+?)"
    rf"|(?:一次)?(?:可以?|能够?|会)?{_CALL}(?P<before>.+?)的(?:是)?{_ZH_ASHES}"
    rf"|(?P<reverse>.+?)是{_ZH_ASHES})"
    rf"{_ZH_END}?"
)
_EN_ASHES = r"(?:(?:which|what) )?(?:spirit ash(?:es)?|ashes) (?!of war\b)"
_EN_QUESTION = re.compile(
    rf"{_EN_ASHES}(?:that |which )?(?:can |will )?"
    rf"summons? (?:the spirits of )?(?:{_EN_COUNT}|(?P<pair>a pair of) )?(?P<body>.+)"
)
_ZH_SOURCE = re.compile(
    r"(?:(?:去|在|从)?(?:哪[里儿]?|何处)|怎么|如何)(?:可以|能|可)?"
    r"(?:(?P<merchant>购买|买到?)|(?P<pickup>捡到|拾取)|拿|得到|找)"
    r"|在哪[里儿]?|在何处|的?(?:获取|获得)(?:位置|地点|方式|方法)"
)
_EN_GET = r"(?:where|how) (?:(?:can|do|could) i |to )(?P<method>get|obtain|find|acquire|buy|pick up)"
_EN_SOURCE = re.compile(
    rf"(?:{_EN_GET}|where (?:is|are)) "
    r"(?:(?:the|an?) )?(?P<title>(?:[^\W\d_][\w'’-]* ){0,10}ash(?:es)?) "
    r"(?P<clause>(?:that |which |to )?(?:can |will |cannot |never |does not |do not |doesn't |don't )?summons? .+)"
)
_ZH_WAR = re.compile(
    rf"(?:{_WHICH}?战灰(?:可以?|会|能够?)?{_CALL}(?P<after>.+?)吗?"
    rf"|(?:可以?|会|能够?)?{_CALL}(?P<before>.+?)的{_WHICH}?战灰{_ZH_END}?)"
)
_EN_WAR = re.compile(
    r"(?:(?:what|which) )?ash(?:es)? of war (?:that |which )?(?:can |will )?summons? (?:a (?!pair of )|an |the )?(.+)"
)
_THROW_ZH = r"(?:会|能|可以)?(?P<air>从空中)?(?:丢掷|投掷|抛掷|扔出|扔)(?P<item>[\u3400-\u9fff]{2,16})"
_AIR = r" from (?:the )?(?:skies|air|sky)"
_THROW_EN = r"(?:hurl(?:s|ing)?|throw(?:s|ing)?|lob(?:s|bing)?) (?P<item>[a-z -]+?)"
_NOUN = r"[\u3400-\u9fff]{2,24}?"
_ZH_NAME = r"(?:“[\u3400-\u9fff]{1,16}”)?[\u3400-\u9fff]{1,24}(?:·[\u3400-\u9fff]{1,12})?"
_EN_NAME = r"[^\W\d_]+(?:['& -]+[^\W\d_]+)*"
_NOUN_FIRST = re.compile(
    rf"(?P<noun>{_NOUN})(?:的灵魂)?(?:,?(?:并且?|还)?(?:让它们|它们)?{_THROW_ZH})?"
)
_ACTION_FIRST = re.compile(rf"{_THROW_ZH}的(?P<noun>{_NOUN})(?:的灵魂)?")
_REVERSE = re.compile(rf"{_THROW_ZH}的{_ZH_REQUEST_COUNT}(?P<noun>{_NOUN})")
_EN_BODY = re.compile(
    r"(?P<noun>[a-z' -]+?)(?: (?:(?:that|which|who) (?:can )?|and (?:have|let|make) them "
    rf"|(?=(?:hurling|throwing|lobbing) )){_THROW_EN}(?P<air>{_AIR})?)?"
)
_ZH_SUMMON = re.compile(rf"(?:能|可以|可)?召唤{_ZH_COUNT}(?P<noun>{_NOUN})的灵魂")
_EN_SUMMON = re.compile(rf"(?:use to )?summons? (?:the spirits of )?{_EN_COUNT}(?P<noun>[a-z' -]+)")
_ZH_OBJECT = re.compile(rf"(?:能|可以|可)?召唤(?:{_ZH_COUNT})?(?P<noun>{_ZH_NAME})的灵魂")
_EN_OBJECT = re.compile(
    rf"(?:summons|use to summon) (?:(?:the |a )?spirits? of )?"
    rf"(?:{_EN_COUNT})?(?:the |an? )?(?P<noun>{_EN_NAME})"
)
_DENIED = re.compile(
    r"(?:不[能会可]|无法|不能够|并非|禁止)召唤|\b(?:not|never|cannot|can't|doesn't|won't) summon\b"
)
_ZH_ACTION = re.compile(
    rf"(?:它们|这些灵魂)?(?:(?P<agile>动作敏捷|行动敏捷|身手敏捷),?|装备(?![^,]*的)[\u3400-\u9fff]{{2,12}},)?"
    rf"{_THROW_ZH}(?:,.*)?"
)
_EN_ACTION = re.compile(
    r"(?:equipped with [a-z -]+, )?(?:these spirits|the spirits|they) "
    r"(?:(?:are [a-z -]+, )?(?P<agile>moving nimbly|are nimble|are agile)(?: like [a-z-]+)? and )?"
    rf"(?:can |will |also )?(?:attack(?P<air>{_AIR})? by )?"
    + _THROW_EN
)


@dataclass(frozen=True, slots=True)
class SummonAcquisition:
    """Keep the complete summon clause and any explicitly named item or method."""

    subject: str
    title: str = ""
    method: str = ""


def summon_acquisition(text: str) -> SummonAcquisition | None:
    text = normalize_query(text).rstrip("?。! .")
    if "骨灰" in text and "战灰" not in text:
        text = text.replace(" ", "").removeprefix("请问").lstrip(",")
        if "的骨灰" not in text or not re.search(_CALL + ".+的骨灰", text):
            return None
        stem, _, tail = text.rpartition("的骨灰")
        if tail:
            source = re.sub(r"^,?(?:能|可以)?", "", tail)
            if OBTAIN_QUESTION.fullmatch(source):
                return SummonAcquisition(stem + "的骨灰")
            if method := _ZH_SOURCE.fullmatch(source):
                return SummonAcquisition(stem + "的骨灰", method=method.lastgroup or "")
            # Do not let an unsupported region or method fall through to a name inside the clause.
            if (ACQUISITION.search(source) or re.search(r"取得|商人|购买|拾取|买得到", source)) and not off_topic(source):
                return SummonAcquisition("")
        elif match := OBTAIN_QUESTION.match(text) or _ZH_SOURCE.match(text):
            return SummonAcquisition(text[match.end():].lstrip(","), method=match.lastgroup or "")
        elif re.match(r"(?:哪[个位家]商人|谁)(?:会)?(?:有售|出售|卖)", text):
            return SummonAcquisition("")
        return None
    if "ash" not in text or " of war" in text:
        return None
    if match := _EN_SOURCE.fullmatch(text):
        title = match["title"]
        if title in ("ashes", "spirit ash", "spirit ashes"):
            title = ""
        method = {"buy": "merchant", "pick up": "pickup"}.get(match["method"], "")
        return SummonAcquisition("ashes " + match["clause"].removeprefix("to "), title, method)
    return None


def war_summon(text: str) -> str | None:
    """A direct request for an Ash of War. Keep every word of the requested effect."""
    text = normalize_query(text).rstrip("?。! .")
    if "战灰" not in text and " of war " not in text:
        return None
    if off_topic(text):
        return None
    if "战灰" in text:
        subject = OBTAIN_QUESTION.sub("", text.replace(" ", "").removeprefix("请问"), count=1)
        if match := _ZH_WAR.fullmatch(subject):
            return match["after"] or match["before"]
    else:
        subject = re.sub(rf"^{_EN_GET} (?:(?:the|an) )?", "", text)
        if match := _EN_WAR.fullmatch(subject):
            return match[1]
    return None


def war_title_matches(effect: str, title: str) -> bool:
    name = normalize_query(title).split(":", 1)[-1]
    if re.search(r"[a-z]", effect):
        return bool(re.search(r"\b" + re.escape(effect) + r"\b", name))
    return re.sub(r"^一[团道股](?=..)", "", effect) in name


def war_effect_in_text(effect: str, body: str) -> bool:
    """A mention outside the evocation, such as a weapon restriction, is not its object."""
    if re.search(r"[a-z]", effect):
        pattern = r"\b(?:summons?|conjures?|call(?:s)? (?:down|forth)) (?:an? |the )?" + re.escape(effect) + r"\b"
    else:
        pattern = r"(?:召唤出?|唤出|唤起|召出|召来|引发)" + re.escape(effect) + r"(?=的|[ ,]|$)"
    return any(re.search(pattern, line) and not re.search(r"不|无法|未|\b(?:not|never|without|cannot|can't|doesn't)\b", line)
               for line in _sentences(body))


def describes_summon(text: str) -> bool:
    """Recognize the target even when its modifiers cannot safely be parsed."""
    text = normalize_query(text)
    if "骨灰" not in text and "ash" not in text:
        return False
    if (ACQUISITION.search(text) or DIRECTIONS.search(text) or off_topic(text)
            or re.search(r"战灰|取得|制作|消耗|需要|任务|支线|升级|强化|调灵|"
                         r"\b(?:ash(?:es)? of war|craft(?:ing)?|costs?|find|fp|quests?|questline|"
                         r"upgrad(?:e[sd]?|ing))\b", text)):
        return False
    if "骨灰" in text:
        text = text.replace(" ", "").rstrip("?。! .")
        count = re.search(r"[一二两三四五六七八九十0-9][名只个位头对]", text)
        throwing = re.search(r"掷|扔", text)
        if re.search(_CALL, text.replace("召唤骨灰", "骨灰")):
            return bool(count or throwing or re.search(
                rf"{_WHICH}(?:召唤)?骨灰|骨灰{_ZH_END}$|^有(?:没有)?.+的骨灰吗$", text,
            ))
        return bool(throwing and (count or re.search(rf"是{_ZH_ASHES}", text)))
    if not re.match(_EN_ASHES, text) or not (call := re.search(r"\bsummons?\b", text)):
        return False
    return text.startswith(("which ", "what ")) or bool(re.search(
        rf"\b(?:{_NUMBER}|a pair of|hurl\w*|throw\w*|lob\w*)\b", text[call.end():],
    ))


def _number(token: str) -> int:
    return int(token) if token.isdecimal() else _NUMBERS[token]


def _requested_count(match: re.Match[str]) -> int | None:
    if match["pair"]:
        return 2
    return _number(match["count"]) if match["count"] else None


def _sentences(text: str) -> list[str]:
    text = re.sub(r"[,，]\s*\n", ",", text)
    return [normalize_query(s).replace("’", "'") for s in re.split(r"[。\n.!?！？]", text) if s.strip()]


def summon_counts(text: str) -> set[int]:
    return {_number(m["count"]) for s in _sentences(text)
            if (m := _ZH_SUMMON.fullmatch(s) or _EN_SUMMON.fullmatch(s))}


def _name(value: str) -> str:
    return value.replace("“", "").replace("”", "").replace(" & ", " and ")


def _objects(statement: str, english: bool) -> set[str]:
    """Keep the full noun in a summon clause, including titles and joint subjects."""
    match = (_EN_OBJECT if english else _ZH_OBJECT).fullmatch(statement)
    if not match:
        return set()
    noun = _name(match["noun"])
    if not english:
        return {noun}
    if match["count"]:
        noun = noun.removeprefix("of ")
    base = re.sub(r" spirits?$", "", noun)
    names = {noun, base}
    if match["count"] and noun.endswith(" spirits") and not base.endswith(("s", "f", "y", "man")):
        names.add(base + "s")
    return names


@dataclass(frozen=True, slots=True)
class SpiritDescription:
    count: int | None
    noun: str
    english: bool
    agile: bool = False
    projectile: str = ""
    airborne: bool = False

    @property
    def object_only(self) -> bool:
        return self.count is None and not (self.agile or self.projectile or self.airborne)

    @classmethod
    def parse(cls, text: str) -> SpiritDescription | None:
        text = normalize_query(text).replace("’", "'").rstrip("?。! .")
        text = re.sub(r"^有(?:没有)?(.+骨灰)吗$", r"\1", text)
        if re.search(r"不|没有|无法|并非|不能|或者|\b(?:not|never|without|or)\b", text):
            return None
        if match := _EN_QUESTION.fullmatch(text):
            body = match["body"]
            agile = re.match(r"(?:nimble|agile) ", body)
            action = _EN_BODY.fullmatch(body[agile.end():] if agile else body)
            if not action:
                if not agile and _requested_count(match) is None and re.fullmatch(_EN_NAME, body):
                    return cls(None, body, True)
                return None
            return cls(_requested_count(match), action["noun"], True, bool(agile),
                       action["item"] or "", bool(action["air"]))
        text = re.sub(r"^(?:请问,?|我想找(?:一[种款个])?)", "", text.replace(" ", ""))
        question = _ZH_QUESTION.fullmatch(text)
        if not question:
            return None
        if question["reverse"]:
            if action := _REVERSE.fullmatch(question["reverse"]):
                return cls(_requested_count(action), action["noun"], False, False, action["item"], bool(action["air"]))
            return None
        counted = re.fullmatch(_ZH_REQUEST_COUNT + r"(?P<body>.+)", question["after"] or question["before"])
        if not counted:
            return None
        body = counted["body"]
        agile = re.match(r"(?:(?:动作|行动|身手)?敏捷)的?", body)
        body = body[agile.end():] if agile else body
        action = _ACTION_FIRST.fullmatch(body) or _NOUN_FIRST.fullmatch(body)
        if not action:
            name = body.removesuffix("的灵魂")
            if not agile and _requested_count(counted) is None and re.fullmatch(_ZH_NAME, name):
                return cls(None, name, False)
            return None
        return cls(_requested_count(counted), action["noun"], False, bool(agile),
                   action["item"] or "", bool(action["air"]))

    def names_object(self, body: str) -> bool:
        """Only the item's own short summon line and explicit usage instruction can name the spirit."""
        if "?" in body or "？" in body:
            return False
        lines = _sentences(body)
        if not lines or _DENIED.search(" ".join(lines)):
            return False
        names = _objects(lines[0], self.english)
        if not names:
            return False
        noun = _name(self.noun)
        # The usage line follows the short description, sometimes after one introductory line.
        caption = lines[1:3]
        if self.english:
            noun = re.sub(r"^(?:the )?spirit of ", "", noun)
            if re.match(r"^an? ", noun) and (summon_counts(lines[0]) or "spirits" in lines[0].split()):
                return False
            noun = re.sub(r"^(?:the |an? )", "", noun)
            instruction = next((s for s in caption if s.startswith("use to summon ")), "")
        else:
            instruction = next((s for s in caption if _ZH_OBJECT.fullmatch(s)), "")
        return noun in names or noun in _objects(instruction, self.english)

    def _noun_matches(self, noun: str, sentences: list[str]) -> bool:
        if self.noun == noun:
            return True
        if not self.english:
            if not noun.endswith(self.noun):
                return False
            reference = re.compile(rf"这{_ZH_COUNT}{re.escape(self.noun)}(?:的|们|是|会|能)")
        else:
            base = noun.removesuffix(" spirits")
            if (noun.endswith(" spirits") and self.noun == base + "s"
                    or noun.startswith("of ") and self.noun == noun[3:]):
                return True
            if not base.strip() or self.noun != base.split()[-1] + "s":
                return False
            reference = re.compile(rf"the {_EN_COUNT}{re.escape(self.noun)}\b")
        return any((m := reference.match(s)) and _number(m["count"]) == self.count for s in sentences)

    def matches(self, text: str) -> bool:
        sentences = _sentences(text)
        summon = _EN_SUMMON if self.english else _ZH_SUMMON
        clauses = [(i, m) for i, s in enumerate(sentences) if (m := summon.fullmatch(s))]
        if {_number(m["count"]) for _, m in clauses} != {self.count}:
            return False
        if not (self.agile or self.projectile):
            return any(self._noun_matches(m["noun"], sentences) for _, m in clauses)
        # Do not carry a pronoun or an omitted subject across unrelated sentences.
        index, last = clauses[-1]
        noun = last["noun"]
        tail = sentences[index + 1:]
        if not tail or not self._noun_matches(noun, sentences):
            return False
        if self.english:
            if len(tail) > 1 and tail[0].startswith("spirits of "):
                tail = tail[1:]
            if re.search(r"\b(?:not|never|cannot|without|enemies|foes)\b", tail[0]):
                return False
            action = _EN_ACTION.fullmatch(tail[0])
        else:
            if len(tail) > 1 and tail[0].endswith("," + noun + "的灵魂"):
                tail = tail[1:]
            action = _ZH_ACTION.fullmatch(tail[0])
        return bool(action and (not self.agile or action["agile"]) and (not self.airborne or action["air"])
                    and (not self.projectile or self.projectile == action["item"]))

"""Resolve a spirit trait only when one local bilingual description supports every requested effect."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import re
from unicodedata import normalize

from elden_rag.domain.guide import guide_id
from elden_rag.domain.mod_items import ModItem, ModItemFact


def spirit_description(item: ModItem) -> ModItemFact | None:
    """Expose the exact reviewed summary, which can be longer than a preview fact allows."""
    if max(len(item.summary_zh), len(item.summary_en)) > 800:
        return None
    return ModItemFact(label_zh="灵体特性", label_en="Spirit traits",
                       value_zh=item.summary_zh, value_en=item.summary_en)


def _text(value: str) -> str:
    return " ".join(normalize("NFKC", value).casefold().replace("’", "'").split())


def _cue(zh: str, en: str) -> re.Pattern[str]:
    return re.compile(rf"(?:{zh})|(?<![a-z0-9])(?:{en})(?![a-z0-9])")


_SUBJECT = _cue("骨灰|灵体|召唤物|召唤灵|英灵", r"spirits?(?: ash(?:es)?| summons?)?|summons?|ash(?:es)?")
_FURY = _cue(r"(?:被|(?:进入|触发|开启)(?:灵体)?)?(?:激怒|狂怒)(?:状态)?(?:之?后|时|下)?",
             r"(?:once|when|while|after|upon|on|if) (?:it is |they are |being )?enraged|"
             r"(?:on|upon|after) enrage|enrage(?:d|s|ment)?|enraging|spirit fury")
_RECOVERY = _cue(
    r"回蓝|补蓝|(?:恢复|回复|返还|补充|回补|回|补)\s*(?:一点|少量|些许|少许|一些)?\s*(?:专注值|蓝量?|fp)|"
    r"(?:专注值|蓝量|fp)\s*(?:回复|恢复|再生)",
    r"(?:(?:restore|recover|regen|regenerate|refill|return|give)s?|replenish(?:es)?|"
    r"restoring|recovering|regenerating|replenishing|giving back|gives? back) "
    r"(?:(?:you|me|us) )?(?:(?:a little|a bit of|a small amount of|some|your|my|our) )?(?:fp|focus points?)|"
    r"(?:fp|focus points?) (?:recovery|regen(?:eration)?|restoration|restore)",
)
_PHASE = _cue(r"(?:切换到|切换至|切换|进入|换到|转入|转为|变成|使[出用])?(?:第?[二2]阶段|[二2]阶)(?:的)?(?:招式|动作|招数)?",
              r"(?:phase (?:two|2)|(?:second|2nd)[ -]phase)(?: move[ -]?set| moves?| attacks?)?")
_PHASE_CHANGE = _cue(
    r"(?:切换[至到]|进入|换到|转入|转为|变成|使[出用])第?[二2]阶段",
    r"(?:(?:switch(?:es)?|changes?|moves?)(?: (?:it|her|him|them))? to |enters? )(?:the )?"
    r"(?:phase (?:two|2)|(?:second|2nd)[ -]phase)|from (?:the )?first[ -]phase move[ -]?set to (?:the )?second",
)
_BAD_CLAIM = _cue(
    r"不|没|无法|未|无效|而非|只在|被动|平时|曾经|以前|移除|失去|停止|降低|减少|改为|或者|旧版|消耗|需要|但|敌人|敌方",
    r"not|no|never|none|cannot|[a-z]+n't|unless|without|passive(?:ly)?|normally|previously|before|"
    r"instead|only if|removed|stops?|loses?|prevents?|blocks?|reduces?|or|costs?|spends?|requires?|"
    r"consumes?|but|however|enemies|enemy",
)
_ZH_EVENT = re.compile(r"(?:激怒|狂怒)(?:状态)?(?:之?后|时|下)")
_EN_EVENT = re.compile(
    r"\b(?:(?:when|while|once|after|if) (?:it is |they are |being )?enraged|"
    r"(?:on|upon|after) enrage|enrage (?:it|them|him|her) (?=for |to )|spirit fury)\b"
)
_CAST = _cue("使用|施放|释放|施展|发动|发出|使出|放出|施法|施咒|用|放",
             r"casts?|casting|uses?|using|performs?|triggers?|activates?")
_FILLER = _cue(
    r"艾尔登法环|法环|重铸|请问|有没有|什么|哪一?[个种只位份名款]|叫什么名字|叫什么|来|进行|"
    r"召唤|谁|可以|能够|还能|也能|会|能|可|同时|一起|还|而且|并且|以及|然后|接着|并|再|也|和|与|又|"
    r"帮我|帮你|给我|给你|为我|为你|少量|少许|一点|些许|一些|有|的|是|在|了|吗|呢|它们|它|时|后|下",
    r"elden ring|reforged|err|which|what|who|a|an|the|that|this|is|are|it|they|them|its|when|"
    r"once|after|while|upon|during|on|in|if|and|also|both|then|with|for|of|to|can|does|do|will|"
    r"gives?|provides?|grants?|little|small|some|you|me|us|i",
)
_PUNCT = re.compile(r"""[\s?,.!。、“”「」『』"'():]+""")
_SMALL = _cue("少量|一点|少许|些许", "small|little|bit")
_IMMEDIATE = _cue("立即|马上|立刻|第一时间", "immediately|instantly|right away|at once")
_NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_HAN_NUMBERS = "一二三四五六七八九十"
_ZH_COUNT = re.compile(rf"^(?:一次)?召唤([{_HAN_NUMBERS}两]|\d+)(?:名|位|个|只)([^。，]{{1,16}})[。，]")
_EN_COUNT = re.compile(r"^(?:call|summon) (" + "|".join(_NUMBERS) + r"|\d+) ([a-z -]{1,50})[.,]")


def _number(value: str) -> int:
    if value in _NUMBERS:
        return _NUMBERS.index(value) + 1
    if value in _HAN_NUMBERS or value == "两":
        return _HAN_NUMBERS.index(value.replace("两", "二")) + 1
    return int(value)


def _count(zh: str, en: str) -> re.Pattern[str] | None:
    left, right = _ZH_COUNT.match(zh), _EN_COUNT.match(en)
    if not left or not right:
        return None
    n = _number(left[1])
    if n != _number(right[1]) or not 1 <= n <= len(_NUMBERS):
        return None
    chars = _HAN_NUMBERS[n - 1] + ("两" if n == 2 else "")
    return _cue(
        rf"(?:召唤(?:出)?)?(?:[{chars}]|{n})(?:名|位|个|只)(?:{re.escape(left[2])}|灵体|召唤物)",
        rf"(?:summons? |calls? )?(?:{_NUMBERS[n-1]}|{n}) (?:{re.escape(right[2])}|spirits?|summons?)",
    )


def _event(text: str, marker: re.Pattern[str]) -> str:
    """Keep one affirmative event clause. Passive actions and unrelated sentences cannot contribute."""
    clause = ""
    for sentence in re.split(r"[。.!?;！？]", text):
        event = marker.search(sentence)
        if not event:
            continue
        if clause or marker.search(sentence, event.end()):
            return ""
        suffix = sentence[event.end():].strip(" ,")
        prefix = sentence[:event.start()].rstrip()
        clause = suffix or prefix.strip(" ,")
        if _BAD_CLAIM.search(clause) or (not prefix.endswith(",") and _BAD_CLAIM.search(prefix)):
            return ""
    return clause


@dataclass(frozen=True, slots=True)
class _Power:
    name: re.Pattern[str]
    zh: re.Pattern[str]
    en: re.Pattern[str]
    kind: str


_TYPE = {
    "sorcery": _cue("魔法|法术|术", "sorcery|spell"),
    "incantation": _cue("祷告|法术", "incantation|spell"),
    "skill": _cue("战技|技能", "skill"),
    "ash_of_war": _cue("战技|技能", "skill"),
}


def _powers(titles: list[tuple[str, str, str]], summaries: str) -> tuple[_Power, ...]:
    zh_counts = Counter(zh for zh, _, _ in titles)
    en_counts = Counter(en for _, en, _ in titles)
    result = []
    for zh, en, kind in titles:
        if zh_counts[zh] != 1 or en_counts[en] != 1 or zh not in summaries:
            continue
        left, right = re.escape(zh), re.escape(en)
        result.append(_Power(
            _cue(left, right),
            re.compile(rf"(?:用|施放|释放|施展|发动|使出|放出)[「“' ]*{left}(?=$|[ ，,并且还与又和为来「」”']|照明)"),
            re.compile(rf"(?:^for |\b(?:casts?|uses?|performs?|triggers?|activates?) )['“]*{right}(?=$|[, '”])"),
            kind,
        ))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class _Trait:
    eid: str
    fact: ModItemFact
    powers: tuple[_Power, ...]
    count: re.Pattern[str] | None
    recovery: bool
    phase: bool
    small: bool
    immediate: bool

    def supports(self, text: str, *, fury: bool, recovery: bool, phase: bool, small: bool) -> bool:
        if (recovery and not self.recovery) or (phase and not self.phase) or (small and not self.small):
            return False
        if self.count:
            text = self.count.sub(" ", text, count=1)
        text, subjects = _SUBJECT.subn(" ", text)
        if not subjects:
            return False
        named = [power for power in self.powers if power.name.search(text)]
        if len(named) > 1 or not (fury and (named or recovery or phase) or named and recovery):
            return False
        if named:
            text = named[0].name.sub(" ", text, count=1)
            text = _TYPE[named[0].kind].sub(" ", text, count=1)
            text = _CAST.sub(" ", text)
            if self.immediate and not recovery:
                text = _IMMEDIATE.sub(" ", text)
            if "照明" in self.fact.value_zh:
                text = text.replace("照明", "")
        if recovery and "帮你" in self.fact.value_zh:
            text = re.sub("帮玩家|为玩家|给玩家", " ", text)
        if phase:
            text = re.sub(r"\b(?:switch(?:es)?|changes?|enters?|moves?)\b", " ", text)
        return not _PUNCT.sub("", _FILLER.sub(" ", text))


def _trait(eid: str, item: ModItem, powers: tuple[_Power, ...]) -> _Trait | None:
    fact = spirit_description(item)
    if not fact:
        return None
    zh, en = _text(fact.value_zh), _text(fact.value_en)
    left, right = _event(zh, _ZH_EVENT), _event(en, _EN_EVENT)
    if not left or not right:
        return None
    count = _count(zh, en)
    if not count and (_ZH_COUNT.match(zh) or _EN_COUNT.match(en)):
        return None
    named = tuple(p for p in powers if p.zh.search(left) and p.en.search(right))
    recovery = bool(_RECOVERY.search(left) and _RECOVERY.search(right))
    phase = bool(_PHASE_CHANGE.search(left) and _PHASE_CHANGE.search(right))
    if not (named or recovery or phase):
        return None
    return _Trait(
        eid, fact, named, count, recovery, phase,
        small=bool(_SMALL.search(left) and _SMALL.search(right)),
        immediate=bool(_IMMEDIATE.search(left) and _IMMEDIATE.search(right)),
    )


class SpiritLookup:
    """Index only same-guide spirit cards and the local names of their documented actions."""

    def __init__(
        self, dataset: str, items: Mapping[str, ModItem], names: Mapping[str, str],
        english: Mapping[str, str | None],
    ) -> None:
        local = re.compile(
            rf"er:(spirit_ash|sorcery|incantation|skill|ash_of_war):{guide_id(dataset)}-[a-z0-9]+(?:-[a-z0-9]+)*"
        )
        spirits: dict[str, ModItem] = {}
        titles: list[tuple[str, str, str]] = []
        for eid, item in items.items():
            match = local.fullmatch(eid)
            if not match or not names.get(eid, "").strip() or not (english.get(eid) or "").strip():
                continue
            if match[1] == "spirit_ash":
                spirits[eid] = item
                continue
            zh, en = _text(names[eid]), _text(english[eid] or "")
            if match[1] == "ash_of_war":
                if not (zh.startswith("战灰:") and en.startswith("ash of war:")):
                    continue
                zh, en = zh.removeprefix("战灰:").strip(), en.removeprefix("ash of war:").strip()
            if re.search(r"[\u3400-\u9fff]", zh) and re.search("[a-z]", en):
                titles.append((zh, en, match[1]))
        powers = _powers(titles, "\n".join(_text(s.summary_zh) for s in spirits.values()))
        self._traits = tuple(t for eid, item in spirits.items() if (t := _trait(eid, item, powers)))

    def match(self, query: str) -> tuple[str, ModItemFact] | None:
        if not self._traits or len(query) > 240:
            return None
        text = _text(query)
        small = bool(_SMALL.search(text))
        text, fury = _FURY.subn(" ", text)
        text, recovery = _RECOVERY.subn(" ", text)
        text, phase = _PHASE.subn(" ", text)
        if fury > 1 or recovery > 1 or phase > 1 or not (fury or recovery):
            return None
        matches = [(row.eid, row.fact) for row in self._traits if row.supports(
            text, fury=bool(fury), recovery=bool(recovery), phase=bool(phase), small=small,
        )]
        return matches[0] if len(matches) == 1 else None

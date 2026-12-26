"""Bind replacement questions to the original bilingual fact on one reviewed Mod card."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
import re
from unicodedata import normalize

from elden_rag.application.mod_replacements import replacement_claim
from elden_rag.domain.guide import guide_id
from elden_rag.domain.mod_items import ModItem, ModItemFact


_OBJECTS = {
    "talisman": ("护符|戒指|指环|项链|饰品", "ring|talisman|charm|necklace|accessory"),
    "weapon": ("武器", "weapon"),
    "shield": ("盾牌|盾", "shield"),
    "armor": ("防具|护甲", "armou?r"),
    "spirit_ash": ("骨灰", "spirit ash(?:es)?|ashes"),
    "mechanic": ("坐骑|灵马|机制", "mount|steed|mechanic"),
}
_UNCERTAIN = re.compile(
    r"不明|未知|未确认|待确认|未核实|待核实|不确定|未记录|不再|旧版|尚未|没有|取消|失效|"
    r"\b(?:unknown|unidentified|unspecified|unconfirmed|unverified|unclear|none|formerly|not|tbd|pending|no longer)\b",
)
_QUOTES = str.maketrans({"‘": "'", "’": "'", "ʼ": "'", "“": '"', "”": '"', "‐": "-", "‑": "-"})


def _text(value: str) -> str:
    text = " ".join(normalize("NFKC", value).casefold().translate(_QUOTES).split())
    text = re.sub(r"\s*\+\s*", "+", text)
    text = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", text)
    return re.sub(r"(?<=[a-z])\s*'\s*s\b", "'s", text)


def _title_pair(zh: str, en: str) -> bool:
    if (_UNCERTAIN.search(zh + " " + en) or re.search(r"或|、|/|\b(?:or|and)\b", zh + " " + en)
            or not re.search(r"[\u3400-\u9fff]", zh) or not re.search("[a-z]", en)):
        return False
    return bool(
        re.fullmatch(r'[\u3400-\u9fffa-z0-9"·.-]+(?:\+\d+)?', zh)
        and re.fullmatch(r"[\w' .-]+(?:\+\d+)?", en) and not re.search(r"[\u3400-\u9fff]", en)
        and zh.partition("+")[2] == en.partition("+")[2]
    )


@lru_cache(maxsize=len(_OBJECTS))
def _question(kind: str) -> re.Pattern[str]:
    zh, en = _OBJECTS[kind]
    if kind != "mechanic":
        zh, en = "装备|物品|" + zh, "item|piece of equipment|" + en
    target = rf"(?:什么|啥|哪(?:一)?[个件把枚种只面]?)(?:{zh})?"
    subject = rf"(?:what|which)(?: (?:{en}))?"
    swap = r"(?:替换|取代|替代|代替)"
    # @ denotes an exact original title. Direction matters: 'what does @ replace' is the reverse question.
    return re.compile(
        rf"(?:请问[, ]*)?(?:"
        rf"@(?:被)?(?:替换|更换|换|变|改|替代)(?:成|为)了?{target}"
        rf"|@(?:被|由)(?:谁|{target})(?:给)?{swap}了?"
        rf"|(?:谁|{target}){swap}了?@"
        rf"|{swap}了?@的(?:{zh})是{target}"
        rf"|@的替代品是{target}"
        rf"|{subject} (?:replace[sd]|has replaced|takes the place of) @"
        rf"|{subject} (?:is|was) @ replaced (?:by|with)"
        rf"|{subject} did @ get replaced (?:by|with)"
        rf"|what (?:is|was) (?:the )?replacement for @"
        rf"|@ (?:is |was )?replaced (?:by|with) {subject}"
        rf"|@ replacement"
        rf")(?:了|呢)?"
    )


_OWNER = re.compile(
    r"(?:在)?鬼武者(?:\s*mod)?(?:\s*(?:里面|里|中))?|(?:^|\bin (?:the )?)(?:elden ring (?:x|×) )?onimusha(?: mod)?\b",
)
_EDITION = re.compile(r"(?:(?:原版|本体|dlc)(?:\s*的)?|(?:the )?(?:vanilla|base game|dlc))\s*@")
_EFFECT_ONLY = re.compile(
    r"(?:它的?)?(?:佩戴)?(?:有什么效果|有什么用|效果(?:如何|是什么|怎么样)?)|"
    r"what (?:does it do|is (?:its|the) effect|effect does it have)",
)
_CONDITION = re.compile(
    r"(?:在)?(?:(?P<low>残血|低血量|低血|(?:at |with )?low (?:health|hp)|when (?:health|hp) is low)"
    r"|(?P<full>满血|满生命值|(?:at |with )?full (?:health|hp)|when (?:health|hp) is full)"
    r"|(?:生命值|血量|hp)低于(?P<zh>\d+)%|低于(?P<limit>\d+)%(?:生命值|血量|hp)"
    r"|below (?P<en>\d+)% (?:health|hp))(?:时|下)?",
)
_STATS = {
    "生命值上限": "maximum hp", "专注值上限": "maximum fp", "精力上限": "maximum stamina",
    "精力恢复速度": "stamina recovery speed", "道具发现力": "item discovery",
    "力气": "strength", "灵巧": "dexterity", "智力": "intelligence", "信仰": "faith", "感应": "arcane",
    "抗死度": "vitality", "理智度": "focus", "免疫力": "immunity", "健壮度": "robustness",
    "魔法伤害": "sorcery damage", "祷告威力": "incantation potency",
    "跳跃攻击伤害": "jump attack damage", "蓄力攻击伤害": "charged attack damage",
    "防御反击伤害": "guard counter damage", "致命一击伤害": "critical damage",
}
_DEFENSES = {
    "物理": "physical", "非物理": "non-physical", "火属性": "fire", "圣属性": "holy", "雷属性": "lightning", "魔力": "magic",
}
_HP_EFFECT = re.compile(
    r"(?:(满血|(?:生命值|血量|hp)低于(\d+)%)时,?)?"
    r"(攻击力(?:提高|提升|增加)|受到的伤害(?:降低|减少))(\d+(?:\.\d+)?%)",
)


def _asks_bonus(question: str, zh: str, en: str, *, percent: bool) -> bool:
    amount = "多少%?" if percent else "多少点?"
    return bool(re.fullmatch(
        rf"(?:能|可)?(?:加|增加|提高|提升){amount}{zh}|{zh}(?:能|可)?(?:加|增加|提高|提升|加成){amount}|"
        rf"how much (?:(?:extra |more )?{en} (?:does it (?:add|grant|give|boost)|do i get)"
        rf"|does it (?:increase|raise|boost) {en})", question,
    ))


def _asks_reduction(question: str, zh: str = "", en: str = "") -> bool:
    source = en + " " if en else "incoming "
    category = zh.replace("属性", "(?:属性)?")
    return bool(re.fullmatch(
        rf"(?:能|可)?(?:{category}减伤多少|(?:减免|降低)多少{category}伤害)|受到的{category}伤害降低多少|"
        rf"how much (?:{en + ' ' if en else ''}damage reduction (?:does it (?:give|grant|provide)|do i get)"
        rf"|does it reduce {source}damage)", question,
    ))


def _direct_effect(question: str, zh: str, en: str, generic: bool) -> bool:
    bonus = re.fullmatch(r"([\u3400-\u9fff]+)提高(\d+(?:\.\d+)?)(%|点)", zh)
    if bonus and (stat := _STATS.get(bonus[1])):
        value = bonus[2] + ("%" if bonus[3] == "%" else "")
        if en not in (f"raises {stat} by {value}", f"increases {stat} by {value}"):
            return False
        return generic or _asks_bonus(question, bonus[1], stat, percent=bonus[3] == "%")
    reduced = re.fullmatch(r"受到的([\u3400-\u9fff]+)伤害降低(\d+(?:\.\d+)?%)", zh)
    if reduced and (stat := _DEFENSES.get(reduced[1])):
        if en != f"reduces {stat} damage taken by {reduced[2]}":
            return False
        return generic or _asks_reduction(question, reduced[1], stat)
    # Descriptive effects can answer an open question, never an asserted stat, amount or condition.
    numbers = re.compile(r"\d+(?:\.\d+)?%?")
    return generic and Counter(numbers.findall(zh)) == Counter(numbers.findall(en))


def _supports_effect(question: str, item: ModItem) -> bool:
    facts = [f for f in item.facts if f.label_zh in ("佩戴效果", "效果") or _text(f.label_en) == "effect"]
    if len(facts) != 1 or facts[0].label_zh not in ("佩戴效果", "效果") or _text(facts[0].label_en) != "effect":
        return False
    zh = _text(facts[0].value_zh).replace(" ", "").rstrip("。.")
    en = _text(facts[0].value_en).rstrip(".")
    if (_UNCERTAIN.search(zh + " " + en) or not re.search(r"[\u3400-\u9fff]", zh)
            or not re.search("[a-z]", en)):
        return False
    generic = bool(_EFFECT_ONLY.fullmatch(question))
    pair = _HP_EFFECT.fullmatch(zh)
    if not pair:
        return _direct_effect(question, zh, en, generic)
    trigger, threshold, stat, bonus = pair.groups()
    metric = "attack" if stat.startswith("攻击") else "guard"
    action = r"(?:raises|increases|boosts) attack power" if metric == "attack" else r"reduces incoming damage"
    suffix = f" below {threshold}% hp" if threshold else " at full hp" if trigger else ""
    if not re.fullmatch(action + " by " + re.escape(bonus + suffix), en):
        return False
    if generic:
        return True

    condition = _CONDITION.search(question)
    if condition:
        specific = condition["zh"] or condition["en"] or condition["limit"]
        if ((condition["low"] and not threshold) or (condition["full"] and trigger != "满血")
                or (specific and specific != threshold)):
            return False
        question = (question[:condition.start()] + question[condition.end():]).strip(" ,")
    if metric == "attack":
        return _asks_bonus(question, "攻击力?", "attack(?: power)?", percent=True)
    return _asks_reduction(question)


@dataclass(frozen=True, slots=True)
class _Claim:
    entity_id: str
    fact: ModItemFact
    kind: str
    edition: int | None
    item: ModItem

    def supports(self, question: str) -> bool:
        edition = _EDITION.search(question)
        if edition:
            label = edition[0]
            if (("dlc" in label and self.edition != 1)
                    or (("本体" in label or "base game" in label) and self.edition != 0)):
                return False
            question = _EDITION.sub("@", question, count=1)
        question = question.replace("the @", "@").strip(" .,:。!?")
        if re.search(r"[\u3400-\u9fff]", question):
            question = question.replace(" ", "")
        match = _question(self.kind).match(question)
        if not match:
            return False
        extra = question[match.end():].strip(" .,。!?")
        if not extra:
            return True
        extra = extra.removeprefix("and ").removeprefix("以及")
        return _supports_effect(extra, self.item)


class ReplacementLookup:
    """Resolve only explicit slots, without inventing a corresponding base catalog ID."""

    def __init__(self, *, dataset: str, items: Mapping[str, ModItem]) -> None:
        self._dataset = dataset
        self._claims: dict[str, _Claim] = {}
        try:
            guide_id(dataset)
        except ValueError:
            return
        identity = re.compile(r"er:([a-z_]+):" + re.escape(dataset) + r"-([a-z0-9]+(?:-[a-z0-9]+)*)")
        candidates: list[tuple[str, str, _Claim]] = []
        for eid, item in items.items():
            owner = identity.fullmatch(eid)
            if not owner or owner[1] not in _OBJECTS or not item.sources:
                continue
            claim = replacement_claim(owner[1], owner[2], item)
            if not claim:
                continue
            zh, en, edition = claim
            fact = next((f for f in item.facts if "替换" in f.label_zh
                         or _text(f.label_zh).replace(" ", "") == "装备对应"), None)
            if fact:
                candidates.append((zh, en, _Claim(eid, fact, owner[1], edition, item)))

        # A collision in either translation invalidates both ways of naming that slot.
        names = Counter(name for zh, en, _ in candidates for name in (zh, en))
        for zh, en, candidate in candidates:
            if names[zh] == names[en] == 1 and _title_pair(zh, en):
                self._claims[zh] = self._claims[en] = candidate

    def match(self, query: str) -> tuple[str, ModItemFact] | None:
        if not self._claims or len(query) > 512:
            return None
        text = _text(query)
        if "@" in text:
            return None
        result = None
        for title, claim in self._claims.items():
            if title not in text:
                continue
            question = text.replace(title, "@", 1)
            for quoted in ('"@"', "'@'", "《@》", "「@」", "【@】"):
                question = question.replace(quoted, "@")
            if self._dataset == "onimusha-guide":
                question = _OWNER.sub("", question, count=1)
            if claim.supports(question):
                if result:
                    return None
                result = claim.entity_id, claim.fact
        return result

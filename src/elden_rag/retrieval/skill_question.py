"""Distinguish a skill used to select equipment from a question about the skill."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

from elden_rag.retrieval.condition_targets import (
    ConditionTarget, WEAPON_TARGETS, compact_target, condition_target,
)
from elden_rag.retrieval.condition_vocabulary import condition_residue
from elden_rag.retrieval.conditions import QueryConditions
from elden_rag.retrieval.mention import MentionMatch, MentionResolver


_DEFAULT = re.compile(
    r"自带|出厂(?:自)?带|固有(?:战技|技能)|战技(?:为|是|叫作?)(?!什么|哪|何|否|怎么)"
    r"|(?:默认|初始|原配|固定)(?:的)?(?:战技|技能|带有|带)"
    r"|\b(?:by default|default skills?|built[- ]in|innate skills?|comes? with|starts? with)\b"
)
_EQUIP = re.compile(
    r"(?:能(?:不能)?|可(?:不可)?以?|可以)(?:装备|装上?|安装|安上?|更?换(?:上|成)?|配上?|镶嵌)"
    r"|装在|装到|装备上|换成|支持|适用(?:于)?|适配|兼容|换上|配在|装得下"
    r"|\b(?:accepts?|takes?|supports?|compatible with|equip(?:ped)?|put|appl(?:y|ied)|slot(?:ted)?|install)\b"
)
_USE = re.compile(
    r"(?:能(?:不能)?|可(?:不可)?以?|可以)(?:使)?用(?:在|于)?|用得了"
    r"|\b(?:can\s+(?:i\s+)?(?:use|run)|can be used|uses?|works? (?:on|with))\b"
)
_ASH = re.compile(r"战灰|\b(?:ash|ashes) of war\b")
_HAS = re.compile(
    r"(?:哪些|什么|哪把|哪种).{1,12}有(?:着|带|战技)?|\b(?:which|what)\b.{1,28}\b(?:have|has|with)\b"
)
_MISSING_NAME = re.compile(
    r"(?:能|可以?)装(?!备|到|在|上身)|(?:能|可以?)换上|(?:战技|战灰)(?:为|是|叫|名)|(?:不存在的|未知的?)战灰"
    r"|\b(?:ash |ashes )of war(?:\s*:|\s+\w+)"
)
_ACTION_NAME = re.compile(
    r"[\u3400-\u9fff·]{1,14}(?:斩|斩击|连刺|猛击|战吼|乱舞|突刺|咆哮|回旋|之术)"
)
_ENGLISH_SLOT = re.compile(
    r"\b(?:have|has|include)\s+(.{1,48}?)\s+by default\b|"
    r"\b(?:put|apply)\s+(.{1,48}?)\s+(?:on|to)\b|\bequip\s+(.{1,48}?)\s*[?.!]*$"
)
_NON_SKILL = re.compile(
    r"\b(?:damage|bleed|poison|sleep|madness|buildup|scaling|frost(?:bite)?|rot|blight|blood loss|"
    r"weight|defen[cs]e|attack|resistance|affinity|reach|range|stamina|fp|requirements?|"
    r"fire|lightning|ice|magic|holy|hands?|shields?|weapons?|armou?r|skills?|my|your|the|a|an|in)\b"
)
_SKILL_WORD = re.compile(r"战技|技能|\b(?:weapon )?skills?\b")
_ASK_ASHES = re.compile(
    r"(?:哪(?:些|种|个|几种)|什么)战灰|战灰(?:有)?哪些|"
    r"\b(?:what|which|list|all) (?:compatible )?ash(?:es)? of war\b"
)
_OWNER = re.compile(
    r"武器|盾牌|兵器|哪(?:一)?[把面]|哪(?:些|种|类)装备|什么装备|\b(?:weapons?|shields?)\b"
)
_NEGATIVE = re.compile(
    r"(?<!能)不能(?:用|装|换|使|配)|(?<!可)不可(?:以)?(?:用|装|换|使|配)|不(?:兼容|适用|自带|带|支持)"
    r"|无法|排除|除了|不要|没有(?:自带|装)|\b(?:not|cannot|can't|without|except|excluding|don't|doesn't)\b"
)
_FRAME = re.compile(
    r"(?:这|那)(?:枚|个|招|种)|战技|技能|战灰|兵器(?=类)|装备(?=上|有)|"
    r"(?:哪几|哪一|哪)(?:些|种|类|把|柄|面|个)|什么|(?:可|能)以?|都|上|的|是|有|在|到|吗|呢|啊|请问|告诉我|帮我|出来|"
    r"还有|同时|并且|并|且|仅限|只看|只有|给|把|所有|挑出来|"
    r"\b(?:i|can|could|be|do|does|by|as|its|their|ash(?:es)? of war|skills?|using|and|to|from)\b"
    r"|[？?!。.！:：;；，,「」“”\" ]+"
)
_SKILLS = ("er:skill:", "er:gem:", "er:ash_of_war:")
_EQUIPMENT = ("er:weapon:", "er:shield:")
_CLASSES = frozenset((*WEAPON_TARGETS, "盾牌", "盾", "武器", "装备"))


@dataclass(frozen=True, slots=True)
class SkillQuestion:
    mode: Literal["default", "compatible", "any"]
    name: str = ""
    skill_ids: tuple[str, ...] = ()
    owner_ids: tuple[str, ...] = ()
    target: ConditionTarget = ConditionTarget()
    issue: str = ""
    return_ashes: bool = False
    generic: bool = False
    excluded_ids: tuple[str, ...] = ()


def _terms(text: str) -> tuple[str, ...]:
    # Remaining words must all be accounted for. A negative or a second,
    # unresolved skill must never become an unrestricted positive search.
    for expression in (_DEFAULT, _EQUIP, _USE, _ASH):
        text = expression.sub(" ", text)
    text = condition_residue(text.replace("兵器", "武器"))
    return tuple(_FRAME.sub(" ", text).split())


def _named_slot(phrase: str, words: list[str]) -> bool:
    """Only ask for clarification. An apparent move name is never evidence of a skill."""
    if re.search(r'[「“"][^\s「」“”"]{1,32}[」”"]', phrase):
        return True
    if any(_ACTION_NAME.fullmatch(word) for word in words):
        return True
    if match := _ENGLISH_SLOT.search(phrase):
        slot = next(group.strip() for group in match.groups() if group)
        return bool(slot and not _NON_SKILL.search(slot) and slot in " ".join(words))
    return False


def _named(text: str, resolver: MentionResolver) -> MentionMatch | None:
    # Resolve short names only when they fill a complete slot (e.g. 冰枪).
    return resolver.whole_name(text) if 1 <= len(text) <= 32 else None


def _ids(mentions: list[MentionMatch], prefixes: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(eid for m in mentions for eid in m.entity_ids if eid.startswith(prefixes)))


def skill_question(
    text: str, mentions: tuple[MentionMatch, ...], conditions: QueryConditions,
    resolver: MentionResolver, *, ignore_type: bool = False,
) -> SkillQuestion | None:
    """Only handle an affirmative binding request with a specific skill or ash."""
    phrase = conditions.description
    default = _DEFAULT.search(phrase)
    equip = _EQUIP.search(phrase)
    use = _USE.search(phrase)
    has = _HAS.search(phrase)
    if not (default or equip or use or has and mentions):
        return None
    skills, owners, other, classes = [], [], [], []
    for mention in mentions:
        if any(key.startswith(_SKILLS) for key in mention.entity_ids):
            skills.append(mention)
        elif any(key.startswith(_EQUIPMENT) for key in mention.entity_ids):
            if mention.normalized_text in _CLASSES and re.search(
                r"(?:哪些|什么|哪几把|所有|全部|每把|各种)\s*$", text[:mention.start],
            ):
                classes.append(mention.normalized_text)
            else:
                owners.append(mention)
        else:
            other.append(mention.normalized_text)

    terms = _terms(phrase)
    if len(terms) > 8:
        return SkillQuestion("any", issue="residual") if skills and owners else None
    for term in terms:
        if term in _CLASSES:
            if term != "装备":
                classes.append(term)
            continue
        candidate = _named(term, resolver)
        if candidate and _ids([candidate], _SKILLS):
            skills.append(candidate)
        elif candidate and _ids([candidate], _EQUIPMENT):
            owners.append(candidate)
        else:
            other.append(term)
    if re.search(r"祷告|魔法|法术|\b(?:spell|sorcery|incantation)\b", phrase):
        return None
    if not (owners or classes or _OWNER.search(phrase)):
        if (not skills and equip and _named_slot(phrase, other)
                and re.search(r"(?:安|装|安装|装备)(?:在|到).{1,32}上|\b(?:put|apply)\b.+\b(?:on|to)\b", phrase)):
            return SkillQuestion("compatible", issue="unresolved")
        return None
    target = ConditionTarget()
    if classes and not ignore_type:
        label = compact_target("".join(classes))
        target = condition_target(label, filtered=True, disjunction=False)
        if target.label != label or not target.entity_types:
            return SkillQuestion("any", issue="target") if skills else None
    if not skills and owners and _ASK_ASHES.search(phrase) and (use or equip):
        if len(owners) != 1 or len(_ids(owners, _EQUIPMENT)) != 1 or _NEGATIVE.search(phrase):
            return SkillQuestion("compatible", issue="negative" if _NEGATIVE.search(phrase) else "target")
        if (other or classes or conditions.clauses or conditions.route or conditions.equipment
                or conditions.branches or conditions.preferences):
            return SkillQuestion("compatible", issue="residual")
        return SkillQuestion("compatible", owners[0].text, owner_ids=_ids(owners, _EQUIPMENT), return_ashes=True)
    if not skills:
        # Asking about an item's skill or a play style is not a request to
        # supply a missing skill name. Require a distinct replacement slot.
        if re.search(r"\bhow (?:do|can|to)\b|怎么|如何", phrase):
            return None
        if _ASK_ASHES.search(phrase) or conditions.clauses and not conditions.branches:
            return None
        if not other and classes and not owners:
            if _NEGATIVE.search(phrase):
                return SkillQuestion("any", issue="negative")
            if (use or equip) and _ASH.search(phrase):
                return SkillQuestion("compatible", target=target, generic=True)
            if (use or default) and _SKILL_WORD.search(phrase):
                empty = resolver.whole_name("无战技")
                excluded = empty.entity_ids if empty else ()
                return SkillQuestion("default", target=target, generic=True, excluded_ids=excluded)
        if not other:
            return None
        named = _named_slot(phrase, other)
        explicit = _MISSING_NAME.search(phrase) or _ASH.search(phrase)
        if owners and default and not (named or re.search(r"战技(?:为|是|叫)(?!什么|哪|何|否|怎么)\s*\S", phrase)):
            return None
        if not (explicit or default and _SKILL_WORD.search(phrase) or named and (equip or default or use)):
            return None
        return SkillQuestion("compatible" if equip else "default", issue="unresolved")

    ids = _ids(skills, _SKILLS)
    has_ash = bool(_ASH.search(text) or any(not key.startswith("er:skill:") for key in ids))
    mode = "default" if default or (has and not (equip or use or has_ash)) else "compatible" if equip or has_ash else "any"
    if len(skills) > 1 or len(owners) > 1 or default and (equip or has_ash):
        return SkillQuestion(mode, issue="multiple")
    if _NEGATIVE.search(phrase):
        return SkillQuestion(mode, issue="negative")
    if other or conditions.preferences or conditions.disjunction or (
        conditions.clauses and not conditions.branches
    ):
        return SkillQuestion(mode, issue="residual")
    return SkillQuestion(mode, skills[0].text, ids, _ids(owners, _EQUIPMENT), target)

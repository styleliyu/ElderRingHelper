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
    r"自带|出厂(?:自)?带|固有(?:战技|技能)|(?:默认|初始|原配|固定)(?:的)?(?:战技|技能|带有|带)"
    r"|\b(?:by default|default skills?|built[- ]in|innate skills?|comes? with|starts? with)\b"
)
_EQUIP = re.compile(
    r"(?:能(?:不能)?|可(?:不可)?以?|可以)(?:装备|装上?|安上?|换上?|安装|配上?|镶嵌)"
    r"|装在|装到|装备上|适用(?:于)?|适配|兼容|换上|配在|装得下"
    r"|\b(?:accepts?|takes?|supports?|compatible with|equip(?:ped)?|put|appl(?:y|ied)|slot(?:ted)?|install)\b"
)
_USE = re.compile(
    r"(?:能(?:不能)?|可(?:不可)?以?|可以)(?:使)?用(?:在|于)?|用得了"
    r"|\b(?:can (?:i )?(?:use|run)|can be used|works? (?:on|with))\b"
)
_ASH = re.compile(r"战灰|\b(?:ash|ashes) of war\b")
_ASK_ASHES = re.compile(
    r"(?:哪(?:些|种|个|几种)|什么)战灰|战灰(?:有)?哪些|"
    r"\b(?:what|which|list|all) (?:compatible )?ash(?:es)? of war\b"
)
_OWNER = re.compile(
    r"武器|盾|兵器|哪(?:些|种|把|类)|什么装备|\b(?:weapons?|shields?|which|what)\b"
)
_NEGATIVE = re.compile(
    r"(?<!能)不能(?:用|装|换|使|配)|(?<!可)不可(?:以)?(?:用|装|换|使|配)|不(?:兼容|适用|自带|带|支持)"
    r"|无法|排除|除了|不要|没有(?:自带|装)|\b(?:not|cannot|can't|without|except|excluding|don't|doesn't)\b"
)
_FRAME = re.compile(
    r"(?:这|那)(?:枚|个|招|种)|战技|技能|战灰|兵器(?=类)|装备(?=上|有)|"
    r"(?:哪几|哪一|哪)(?:些|种|类|把|柄|面|个)|什么|(?:可|能)以?|都|上|的|是|有|在|到|吗|呢|啊|请问|"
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


def _terms(text: str) -> tuple[str, ...]:
    # Remaining words must all be accounted for. A negative or a second,
    # unresolved skill must never become an unrestricted positive search.
    for expression in (_DEFAULT, _EQUIP, _USE, _ASH):
        text = expression.sub(" ", text)
    text = condition_residue(text.replace("兵器", "武器"))
    return tuple(_FRAME.sub(" ", text).split())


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
    if not (default or equip or use):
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

    for term in _terms(phrase):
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
    if not (owners or classes or _OWNER.search(phrase)):
        return None
    if not skills and owners and _ASK_ASHES.search(phrase) and (use or equip):
        if len(owners) != 1 or len(_ids(owners, _EQUIPMENT)) != 1 or _NEGATIVE.search(phrase):
            return SkillQuestion("compatible", issue="negative" if _NEGATIVE.search(phrase) else "target")
        if (other or classes or conditions.clauses or conditions.route or conditions.equipment
                or conditions.branches or conditions.preferences):
            return SkillQuestion("compatible", issue="residual")
        return SkillQuestion("compatible", owners[0].text, owner_ids=_ids(owners, _EQUIPMENT), return_ashes=True)
    if not skills:
        # No named ability in "Which ashes can I put on this weapon?" or
        # "weapons with innate bleed". These have different result types.
        if (not other or conditions.clauses or conditions.equipment
                or not (equip or (use or default) and re.search(r"战技|技能|战灰|\bskill", phrase))):
            return None
        if re.search(r"哪(?:些|种|个)战灰|什么战技|\b(?:which|what) (?:ashes|skills?)\b", phrase):
            return None
        return SkillQuestion("compatible" if equip else "default", issue="unresolved")

    ids = _ids(skills, _SKILLS)
    has_ash = bool(_ASH.search(text) or any(not key.startswith("er:skill:") for key in ids))
    mode = "default" if default else "compatible" if equip or has_ash else "any"
    if len(skills) > 1 or len(owners) > 1 or default and (equip or has_ash):
        return SkillQuestion(mode, issue="multiple")
    if _NEGATIVE.search(phrase):
        return SkillQuestion(mode, issue="negative")
    if other or conditions.preferences or conditions.disjunction or (
        conditions.clauses and not conditions.branches
    ):
        return SkillQuestion(mode, issue="residual")
    target = ConditionTarget()
    if classes and not ignore_type:
        label = compact_target("".join(classes))
        target = condition_target(label, filtered=True, disjunction=False)
        if target.label != label or not target.entity_types:
            return SkillQuestion(mode, issue="target")
    return SkillQuestion(mode, skills[0].text, ids, _ids(owners, _EQUIPMENT), target)

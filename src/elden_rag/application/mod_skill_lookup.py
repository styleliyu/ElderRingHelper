"""Resolve an equipment operation to a single reviewed, same-guide skill fact."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import re
from unicodedata import normalize

from elden_rag.domain.guide import guide_id
from elden_rag.domain.mod_items import ModItem, ModItemFact
from elden_rag.storage.guide_links import GuideLink


def _text(value: str | None) -> str:
    return " ".join(normalize("NFKC", value or "").casefold().replace("’", "'").split())


def _operation(zh: str, en: str) -> re.Pattern[str]:
    return re.compile(rf"(?:{zh})|(?<![a-z0-9])(?:{en})(?![a-z0-9])")


# A cue must be present in BOTH readings of the same reviewed fact. The label
# often carries the button while the value contains the action or effect.
_CUES = {
    "skill": _operation("战技键", r"l2|lt|left trigger|skill button"),
    "guard": _operation("防御键", r"l1|lb|left bumper|guard button"),
    "light": _operation("轻击|轻攻|轻重|普通攻击", r"r1|rb|light|normal attack|right bumper"),
    "heavy": _operation("重击|重攻|轻重", r"r2|rt|heavy|strong attack|right trigger"),
    "hold": _operation("长按|按住", r"hold(?:s|ing)?|held"),
    "release": _operation("松开|松掉|放开", r"release[ds]?|releasing|let go"),
    "tap": _operation("点按|轻按|短按", r"taps?|tapping"),
    "first": _operation("首次|第一次|初次", r"first (?:use|cast|activation|press|l2)|1st use"),
    "second": _operation("第二次|二次|再次|再按|再放", r"(?:second|2nd) (?:use|cast|activation|press|l2)|"
                         r"twice|again|recast|a further (?:l2|r1|r2)"),
    "sheath": _operation("收刀|纳刀|入鞘|收剑", r"sheath(?:e[sd]?|ing)?"),
    "draw": _operation("拔刀|出鞘|拔剑", r"draw(?:n|ing)?|unsheath(?:e[sd]?|ing)?"),
    "stance": _operation("架势|居合", r"stance|iai"),
    "follow": _operation("追击|派生|连段|连招", r"follow[ -]?ups?|combo|chain"),
    "charge": _operation("蓄力|蓄能", r"charg(?:e[ds]?|ing)|full power"),
    "projectile": _operation("弹射|能量弹|远程弹|发射|射出|投射物", r"projectiles?|shots?|shoot(?:s|ing)?"),
    "throw": _operation("投掷|掷出|投出", r"throw(?:n|ing|s)?|hurl(?:s|ing)?"),
    "slash": _operation("斩击|交叉斩|十字斩|挥砍", r"slash(?:es|ing)?|cross[ -]?cut"),
    "flurry": _operation("连斩|连续斩|连砍|乱舞", r"flurry|barrage|rapid (?:hits|slashes)"),
    "teleport": _operation("瞬移|传送", r"teleport(?:s|ing)?"),
    "slam": _operation("下砸|砸地|重砸", r"slam(?:s|ming)?"),
    "parry": _operation("弹反|格挡反击", r"parry|parrying|guard counter"),
    "dodge": _operation("闪避|翻滚|后撤步", r"dodg(?:e|ing)|roll|backstep"),
}
_BUTTONS = frozenset({"skill", "guard", "light", "heavy"})
_OUTCOMES = frozenset({"projectile", "throw", "slash", "flurry", "teleport", "slam", "parry", "dodge"})
_NEGATIVE = _operation(
    "不可|不再|不能|没有|没法|无法|并非|不是|不支持|不适用|无需|不需要|不要|不会|不按|"
    "取消|失效|移除|旧版|旧攻略|曾经|未能|非默认|非原配",
    r"no|not|never|without|cannot|[a-z]+n't|instead of|removed|formerly|previously|used to|older guides?",
)
_OUT_OF_SCOPE = _operation(
    "获取|获得|哪里|哪买|掉落|商人|替换|兼容|可以装|战灰|质变|版本|强化等级|攻击力|伤害|"
    "属性|要求|重量|消耗|专注值|削韧|出血|数值|倍率|大于|小于|不低于|至少|至多",
    r"where|buy|get|obtain|acquire|drops?|compatible|equip|replaces?|ash(?:es)? of war|affinity|"
    r"version|level|upgrade|scaling|stats?|weight|requirements?|fp|costs?|damage|attack power|ar|"
    r"bleed|at least|at most|more than|less than|how heavy|how light|vs|versus",
)
_SKIP_LABEL = _operation(
    "对应武器|适用武器|武器获取|旧|版本|注意|区别|消耗|来源|获取|需求|兼容",
    r"weapon|version|cost|older|caution|source|requirements?|compatible|acquisition|other input",
)
_NUMBER = re.compile(r"[0-9]|[<>≤≥=％%]")
_CONTROL = re.compile(r"(?<![a-z0-9])(?:[lr][12]|1st|2nd)(?![a-z0-9])")
_ASCII = re.compile("[a-z0-9]")
_HAN = re.compile("[\u3400-\u9fff]")


def _cues(text: str) -> frozenset[str]:
    return frozenset(tag for tag, pattern in _CUES.items() if pattern.search(text))


@dataclass(frozen=True, slots=True)
class _Evidence:
    fact: ModItemFact
    cues: frozenset[str]
    words: frozenset[str]


def _words(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z]{4,}", text) + re.findall(r"(?=([\u3400-\u9fff]{2}))", text))


def _evidence(card: ModItem) -> tuple[_Evidence, ...]:
    result = []
    for fact in card.facts:
        zh = _text(f"{fact.label_zh} {fact.value_zh}")
        en = _text(f"{fact.label_en} {fact.value_en}")
        if (_SKIP_LABEL.search(_text(f"{fact.label_zh} {fact.label_en}"))
                or _NEGATIVE.search(zh) or _NEGATIVE.search(en)):
            continue
        common = _cues(zh) & _cues(en)
        if common:
            result.append(_Evidence(fact, common, _words(f"{zh} {en}")))
    return tuple(result)


def _best_fact(rows: tuple[_Evidence, ...], requested: frozenset[str], words: frozenset[str]) -> ModItemFact | None:
    if not requested.issubset(frozenset().union(*(row.cues for row in rows))):
        return None
    # A button and its modifier, or a chosen branch and its result, must be
    # attested together. A stance setup may be separate from the follow-up.
    branches = requested & {"light", "heavy"}
    outcomes = requested & _OUTCOMES
    for left, right in (
        (requested & _BUTTONS, requested & {"hold", "release", "tap"}),
        (branches, outcomes),
        (requested & {"first", "second"}, outcomes),
    ):
        if left and right and not any(left & row.cues and right <= row.cues for row in rows):
            return None

    def rank(row: _Evidence) -> tuple[int, int, int, int]:
        matched = requested & row.cues
        return len(matched & _OUTCOMES), len(matched), len(row.words & words), -len(row.cues - requested)

    return max(rows, key=rank).fact


class SkillLookup:
    """Build once from one mounted guide. Matching only reads the resulting index."""

    def __init__(
        self, *, dataset: str, items: Mapping[str, ModItem], names_zh: Mapping[str, str],
        names_en: Mapping[str, str | None], links: Iterable[GuideLink],
        aliases: Mapping[str, Iterable[str]] | None = None,
    ) -> None:
        local = re.compile(rf"er:([a-z_]+):{guide_id(dataset)}-[a-z0-9]+(?:-[a-z0-9]+)*")
        owners: dict[str, set[str]] = defaultdict(set)
        names: dict[str, tuple[str, str]] = {}
        kinds: dict[str, str] = {}
        for eid, zh in names_zh.items():
            match = local.fullmatch(eid)
            if match is None:
                continue
            names[eid] = (_text(zh), _text(names_en.get(eid)))
            kinds[eid] = match[1]
            other = aliases.get(eid, ()) if aliases else ()
            if isinstance(other, str):
                other = (other,)
            for name in (*names[eid], *other):
                if key := _text(name):
                    owners[key].add(eid)

        equipment = {e for e, kind in kinds.items() if kind in {"weapon", "shield"} and all(names[e])}
        skills = {e for e in items if kinds.get(e) == "skill" and all(names[e])}
        available: dict[str, set[str]] = defaultdict(set)
        verified = {name for eid in equipment for name in names[eid]}
        for link in links:
            source, target = link.source_id, link.target_id
            if (link.kind in {"fixed_skill", "default_skill"} and source in equipment and target in skills
                    and link.source_type == kinds[source] and link.target_type == "skill"
                    and link.evidence_id in {source, target}
                    and (_text(link.source_name_zh), _text(link.source_name_en)) == names[source]
                    and (_text(link.target_name_zh), _text(link.target_name_en)) == names[target]):
                available[source].add(target)

        facts = {}
        for skill in skills:
            card = items[skill]
            facts[skill] = _evidence(card)
            for fact in card.facts:
                if (_text(fact.label_zh) != "对应武器"
                        or _text(fact.label_en) not in {"associated weapon", "weapon"}):
                    continue
                zh, en = _text(fact.value_zh), _text(fact.value_en)
                matches = owners.get(zh, set())
                if (not _HAN.search(zh) or not re.search("[a-z]", en) or _HAN.search(en)
                        or len(matches) != 1 or matches != owners.get(en)):
                    continue
                owner = next(iter(matches))
                if owner in equipment:
                    available[owner].add(skill)
                    verified.update((zh, en))

        self._skills = {}
        for owner, ids in available.items():
            choices = tuple((eid, facts[eid]) for eid in sorted(ids) if facts[eid])
            if choices:
                self._skills[owner] = choices
        self._direct = frozenset(owners)
        surface: dict[str, list[tuple[str, str | None]]] = defaultdict(list)
        for name, ids in owners.items():
            if ids & equipment:
                # Longer equipment names shadow shorter names even when the
                # longer entry has no skill card or is an unconfirmed alias.
                owner = next(iter(ids)) if len(ids) == 1 and name in verified else None
                surface[name[0]].append((name, owner))
        self._surface = {key: tuple(sorted(group, key=lambda pair: -len(pair[0])))
                         for key, group in surface.items()}

    def _equipment(self, text: str) -> tuple[str, str] | None:
        owner = None
        rest = []
        start = 0
        for pos, char in enumerate(text):
            if pos < start or (pos and _ASCII.fullmatch(char) and _ASCII.fullmatch(text[pos - 1])):
                continue
            for name, eid in self._surface.get(char, ()):
                if not text.startswith(name, pos):
                    continue
                end = pos + len(name)
                if end < len(text) and _ASCII.fullmatch(name[-1]) and _ASCII.fullmatch(text[end]):
                    continue
                if not eid or (owner and owner != eid):
                    return None
                owner = eid
                rest.append(text[start:pos])
                start = end
                break
        return (owner, " ".join((*rest, text[start:]))) if owner else None

    def match(self, query: str) -> tuple[str, ModItemFact] | None:
        text = _text(query)
        if not self._skills or text.strip(" ?!.。") in self._direct:
            return None
        resolved = self._equipment(text)
        if not resolved:
            return None
        owner, question = resolved
        if (_NEGATIVE.search(question) or _OUT_OF_SCOPE.search(question)
                or _NUMBER.search(_CONTROL.sub("", question))):
            return None
        requested = _cues(question)
        if not requested or requested <= {"hold", "release", "tap"}:
            return None
        words = _words(question)
        matches = [(eid, fact) for eid, rows in self._skills.get(owner, ())
                   if (fact := _best_fact(rows, requested, words))]
        return matches[0] if len(matches) == 1 else None

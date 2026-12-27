"""Recognize complete equipment names in constrained questions, never reference objects."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from elden_rag.retrieval.base import SearchRequest, normalize_query
from elden_rag.retrieval.conditions import QueryConditions
from elden_rag.retrieval.condition_targets import ARMOR_TARGETS, WEAPON_TARGETS
from elden_rag.retrieval.condition_vocabulary import condition_residue
from elden_rag.retrieval.equipment_language import has_upgrade_request, weapon_title_frame
from elden_rag.retrieval.mention import MentionMatch, MentionResolution, MentionResolver


_WEAPONS = frozenset(("weapon", "shield"))
_GEAR = _WEAPONS | {"talisman", "armor"}
_GENERIC = frozenset((*ARMOR_TARGETS, *WEAPON_TARGETS, "护符", "防具", "装备", "盾牌", "盾", "武器"))
_LIST_PREFIX = re.compile(r"(?:哪些|哪几[把件面]|(?:找|推荐|来)一[把件面]|\b(?:a|an|any|each|every|some))\s*$")
_SHORT = r"(?:[\u3400-\u9fff]{2}|[a-z]{2,3})"
_SHORT_TITLE = re.compile(_SHORT)
_PLUS = r"\+\s*\d{1,3}(?![\d.])"
_LEVEL_TITLE = re.compile(
    rf"^\s*(?:(?:请问|请查|查询|看看)\s*)?(?:(?P<before>{_SHORT})\s*(?:at\s+|在)?{_PLUS}"
    rf"|{_PLUS}\s*的?\s*(?P<after>{_SHORT})(?=\s|$))"
)
_JOIN = re.compile(r"(?:[，,、;；:：和与及]|以及|并且|且|\band\b)")
_GEAR_SUFFIX = re.compile(r"这(?:把(?:武器|刀|剑)|面盾牌?|件(?:防具|装备)|枚护符)的?$")
_START = re.compile(r"^(?:(?:请问|请查|请帮我|查询|确认|看看|这把|这件|这面|does\b|do\b|both\b|['’]s\b)\s*)+")
_END = re.compile(
    r"(?:[中里]\s*的?是?哪一?[个把件]|的|是否|当中|之中|里面|哪个|哪把|哪些|符合|满足|吗|呢|[?？。., ，])+$"
)
_NEGATIVE = re.compile(
    r"除了|除外|除去|除[^，,；;。]{0,48}以外|不要|排除|别选|别要|\b(?:other than|except|excluding|exclude)\b"
)
_PROPERTY = re.compile(
    r"^\s*[:：]?\s*(?:的|['’]s|with\b|at\b)?\s*"
    r"(?:重量|力量|灵巧|智力|信仰|感应|强化|\+\d|"
    r"weigh(?:s|t|ing)?\b|str(?:ength)?\b|dex(?:terity)?\b|int(?:elligence)?\b|fai(?:th)?\b|arc(?:ane)?\b)"
)
_VISUAL = re.compile(
    r"外形|图案|纹路|花纹|造型|发光|发亮|火花|光芒|闪光|光效|"
    r"\b(?:glow(?:s|ing)?|flaming|sparks?|shining|engraved|pattern(?:s|ed)?|design)\b"
)
_REFERENCE = re.compile(
    r"比|像|类似|相似|替代|代替|相同|一样|搭配|来源|传说|故事|掉落|获得|战技|战灰|关联|相关|其他|别的|"
    r"\b(?:like|similar|than|alternatives?|replacements?|instead|compare\w*|related|lore|legend\w*|"
    r"source|drops?|skills?|ashes?|other)\b"
)


def _category(value: str) -> bool:
    return value in _GENERIC or value.isascii() and condition_residue(value) in _GENERIC


def framed_classes(text: str, mentions: tuple[MentionMatch, ...]) -> tuple[tuple[int, int], ...]:
    """Singular titles like 'Dagger' may be class nouns in explicit list requests."""
    configuration = has_upgrade_request(text)
    return tuple((m.start, m.end) for m in mentions
                 if (configuration or _LIST_PREFIX.search(text[:m.start])) and _category(m.normalized_text))


def _equipment_names(
    matches: tuple[MentionMatch, ...], resolver: MentionResolver, kinds: frozenset[str],
    *, allow_ambiguous: bool = False,
) -> tuple[str, ...]:
    if not matches or any(
        (m.kind == "ambiguous" and not allow_ambiguous) or not m.entity_ids or _category(m.normalized_text)
        for m in matches
    ):
        return ()
    ids = tuple(dict.fromkeys(eid for m in matches for eid in m.entity_ids))
    entities = resolver.entities_for_ids(ids)
    if not all((entities.get(eid) or {}).get("entity_type") in kinds for eid in ids):
        return ()
    # SearchRequest folds case. Recover exact English titles without replacing aliases.
    names = {}
    for match in matches:
        labels = (entities[eid].get("name_en") for eid in match.entity_ids)
        names[match.normalized_text] = next(
            (label for label in labels if label and normalize_query(label) == match.normalized_text),
            match.text,
        )
    return tuple(names.values())


def weapon_context(
    resolution: MentionResolution, resolver: MentionResolver,
) -> tuple[MentionResolution, tuple[str, ...]]:
    """Supply the target removed by name masking for +N and English status syntax."""
    text = resolution.query
    upgrade = has_upgrade_request(text)
    if not upgrade and not re.search(
        r"\b(?:innate|native|intrinsic|inherent|naturally|without|exclude|excluding|do not)\b", text,
    ):
        return resolution, ()
    frame = weapon_title_frame(text, {m.start for m in resolution.mentions})
    if frame is None:
        return resolution, ()
    if not resolution.mentions and (slot := _LEVEL_TITLE.match(frame) or _LEVEL_TITLE.match(text)):
        title = slot["before"] or slot["after"]
        named = resolver.resolve(title)
        if (len(named.mentions) == 1 and named.mentions[0].text == title
                and (names := _equipment_names(named.mentions, resolver, _WEAPONS, allow_ambiguous=upgrade))):
            start = slot.start("before" if slot["before"] else "after")
            mention = replace(named.mentions[0], start=start, end=start + len(title))
            return replace(named, query=text, mentions=(mention,)), names
    # A collision between two weapon titles is still an upgrade request. It cannot supply an owner.
    return resolution, _equipment_names(resolution.mentions, resolver, _WEAPONS, allow_ambiguous=upgrade)


@dataclass(frozen=True, slots=True)
class ConditionSubjects:
    matches: tuple[MentionMatch, ...] = ()
    names: tuple[str, ...] = ()
    issue: str = ""

    def diagnostics(self) -> dict[str, object]:
        if not self.matches:
            return {}
        return {
            "condition_subject_ids": list(dict.fromkeys(eid for m in self.matches for eid in m.entity_ids)),
            "condition_subject_names": list(self.names),
            "condition_subject_mentions": [m.as_dict() for m in self.matches],
        }


def _complete_titles(
    text: str, residual: str, mentions: tuple[MentionMatch, ...], resolver: MentionResolver,
) -> tuple[MentionMatch, ...]:
    """Recover short names only in a complete remaining name slot, never inside prose."""
    matches = list(mentions)
    visual = False
    for part in _JOIN.split(residual):
        slot = _GEAR_SUFFIX.sub("", part.strip())
        title = _END.sub("", _START.sub("", slot)).removeprefix("的").strip(" 「」『』“”\"")
        if not title or (len(matches) == 1 and title in {"它", "it", "it got"}):
            continue
        if _VISUAL.search(title):
            visual = True
            continue
        if not _SHORT_TITLE.fullmatch(title) or _category(title) or len(matches) >= 8:
            return ()
        position = next((span for span in re.finditer(re.escape(title), text)
                         if not any(m.start < span.end() and span.start() < m.end for m in matches)), None)
        match = resolver.whole_name(title) if position else None
        if match is None:
            return ()
        matches.append(replace(match, start=position.start(), end=position.end()))
    matches.sort(key=lambda m: m.start)
    if any(a.end == b.start for a, b in zip(matches, matches[1:])):
        return ()
    if visual and (len(matches) != 1 or matches[0].start or _REFERENCE.search(residual)
                   or not _PROPERTY.match(text[matches[0].end:])):
        return ()
    return tuple(matches)


def condition_subjects(
    resolution: MentionResolution, resolver: MentionResolver, conditions: QueryConditions, request: SearchRequest,
    *, weapon_names: tuple[str, ...], manual_numeric: bool,
) -> ConditionSubjects:
    """Provide verified candidate IDs only. The application intersects all caller restrictions."""
    if (not (conditions.branches or conditions.equipment or conditions.clauses or manual_numeric)
            or conditions.issues or conditions.route
            or request.catalog_regions or request.catalog_acquisition_types or request.filters.region
            or request.filters.acquisition_type or request.filters.location):
        return ConditionSubjects()
    if request.automatic_conditions and _NEGATIVE.search(conditions.description):
        return ConditionSubjects(issue="暂不支持按名称排除装备，请撤销排除要求或分别查询。")
    if weapon_names and any(m.kind == "ambiguous" for m in resolution.mentions):
        if conditions.equipment and "equipment:subject" not in request.ignored_conditions:
            return ConditionSubjects(issue="这个名称对应多件装备，请用更明确的名称或英文名指定要核对的武器。")
        return ConditionSubjects()
    matches = _complete_titles(resolution.query, conditions.description, resolution.mentions, resolver)
    if weapon_names and matches == resolution.mentions:
        return ConditionSubjects(matches, weapon_names)
    names = _equipment_names(matches, resolver, _GEAR)
    return ConditionSubjects(matches, names) if names else ConditionSubjects()

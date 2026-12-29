"""Resolve explicit character requests before broad relationship and quest recall."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
import re
import sqlite3
from typing import Any

from elden_rag.application.search_subjects import explicit_conditions, question_notice
from elden_rag.domain.search_scope import ContentScope, content_scope_allows
from elden_rag.retrieval.base import Candidate, SearchRequest, normalize_query
from elden_rag.retrieval.intent import QueryIntent
from elden_rag.retrieval.planner import QueryPlan
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import RepositoryVersionError


@dataclass(frozen=True, slots=True)
class _RelationRole:
    label: str
    label_en: str
    pattern: re.Pattern[str]
    incoming: tuple[str, ...] = ()
    outgoing: tuple[str, ...] = ()
    symmetric: tuple[str, ...] = ()


def _names(zh: str, en: str, *, extra: str = "") -> re.Pattern[str]:
    return re.compile(
        rf"(?:谁是)?(.+?)\s*(?:的\s*)?(?:{zh})(?:都有谁|有谁|有哪些人?|是谁|分别是谁)?"
        rf"|(?:who (?:is|are) )?(.+?)(?:['’]s)?\s+(?:{en})"
        rf"|(?:who (?:is|are) )?(?:the )?(?:{en}) of\s+(.+)" + extra, re.I,
    )


_SERVE = r"(?:侍奉|追随(?!者)|效忠于?|效命于|效力于)"
_SERVE_TARGET = rf"{_SERVE}(?:的(?:主人|对象)?是)?"
_DUTY = r"(?:效命|效力)"
_CJK_GAP = re.compile(r"(?<=[\u4e00-\u9fff”」]) (?=[\u4e00-\u9fff])")
_ROLES = {
    "followers": _RelationRole(
        "直接追随关系", "Direct followers",
        _names("追随者|随从|侍从", "followers|servants",
               extra=rf"|(?:谁{_SERVE}|who serves\s+(?!as\b))(.+)|谁为(.+?){_DUTY}|谁向(.+?)效忠"),
        incoming=("serves",),
    ),
    "allegiance": _RelationRole(
        "效忠对象", "Who they serve",
        re.compile(rf"(.+?)\s*(?:{_SERVE_TARGET}谁|为谁{_DUTY}|向谁效忠)|whom? does (.+?) (?:serve|follow)", re.I),
        outgoing=("serves",),
    ),
    "parents": _RelationRole(
        "已收录的父母", "Recorded parents",
        _names("父母|双亲", "parents?"), outgoing=("child_of",),
    ),
    "children": _RelationRole(
        "已收录的子女", "Recorded children", _names("子女|儿女|孩子", "children|child"), incoming=("child_of",),
    ),
    "siblings": _RelationRole(
        "已收录的兄弟姐妹", "Recorded siblings", _names("兄弟姐妹|兄弟姊妹|手足", "siblings?"),
        symmetric=("sibling_of",),
    ),
    "spouses": _RelationRole(
        "已收录的配偶", "Recorded spouses",
        _names("配偶", "spouses?", extra=r"|(.+?)(?:和|与)谁结婚|who (?:is|was) (.+?) married to"),
        symmetric=("spouse_of",),
    ),
    "family": _RelationRole(
        "亲属（父母、子女、兄弟姐妹、配偶）", "Family (parents, children, siblings and spouses)",
        _names("亲属|家人|亲人", "relatives|family(?: members)?"),
        incoming=("child_of",), outgoing=("child_of",), symmetric=("sibling_of", "spouse_of"),
    ),
}
_PERSON_TYPES = ("character", "boss")
_ZH_TITLE = r"(?P<title>[\u4e00-\u9fff]{2,10})"
_WHICH_TITLE = rf"哪(?:一)?[位名个]\s*{_ZH_TITLE}"
_EN_TITLE = r"(?:which|what) (?P<title>[a-z-]{3,24}(?: [a-z-]{2,24})?)"
_DESCRIBED_ALLEGIANCE = (
    re.compile(rf"(?P<name>.+?)\s*{_SERVE_TARGET}\s*{_WHICH_TITLE}"),
    re.compile(rf"(?P<name>.+?)\s*{_SERVE}的(?!主人是谁|对象是谁)(?:那位)?{_ZH_TITLE}是谁"),
    re.compile(rf"{_WHICH_TITLE}是(?P<name>.+?){_SERVE}的主人"),
    re.compile(rf"(?P<name>.+?)\s*为\s*{_WHICH_TITLE}\s*(?:{_DUTY}|服务)"),
    re.compile(rf"(?P<name>.+?)\s*向\s*{_WHICH_TITLE}\s*效忠"),
    re.compile(rf"{_EN_TITLE} does (?P<name>.+?) "
               r"(?:serve|follow|pledge allegiance to|swear fealty to)"),
    re.compile(rf"(?P<name>.+?) (?:serves|follows) {_EN_TITLE}"),
)
_ROLE_SUFFIX = re.compile(r"(?:骑士|战士| (?:knight|warrior))$")
_WITCH_TITLES = frozenset(("witch", "女巫", "魔女"))
_CHILD_QUESTION = re.compile(r"(.+?)\s*是谁的孩子|whose child is (.+?)|(.+?) is whose child", re.I)
_QUEST = re.compile(
    r"(.+?)\s*(?:的\s*)?(?:支线(?:任务)?|任务线)(?:流程|攻略)?"
    r"|(.+?)(?:['’]s)?\s+quest(?:\s*line)?(?: guide| walkthrough)?", re.I,
)
_STEP = re.compile(
    r"(.+?)\s*(?:的\s*)?(?:支线(?:任务)?|任务线?)\s*第\s*([0-9]+)\s*步"
    r"|(.+?)(?:['’]s)?\s+quest(?:\s*line)?\s+step\s*#?\s*([0-9]+)", re.I,
)


def numbered_quest(request: SearchRequest) -> tuple[str, int] | None:
    if (not request.automatic_conditions or "question" in request.ignored_conditions
            or explicit_conditions(request) or not any(c.isdecimal() for c in request.query)):
        return None
    match = _STEP.fullmatch(request.query.strip().rstrip("?？。!！").strip())
    if not match:
        return None
    name, digits = match.groups()[:2] if match[1] else match.groups()[2:]
    return name.strip(), int(digits) if len(digits) <= 4 else 0


def _fact_sources(refs: Any) -> set[tuple[str, str]]:
    return {(ref["source_id"], ref["revision"]) for ref in refs or ()
            if isinstance(ref, Mapping) and ref.get("kind") == "fact" and ref.get("source_id") and ref.get("revision")}


def _formal_titles(entity: Mapping[str, Any]) -> set[str]:
    """Use delimited titles to avoid substring matches such as Witch-Hunter."""
    titles = set()
    zh = normalize_query(entity.get("name_zh") or "")
    if match := re.match(r"“([^”]+)”|「([^」]+)」", zh):
        titles.add(match[1] or match[2])
    en = normalize_query(entity.get("name_en") or "")
    if match := re.fullmatch(r"(?:\S+|.+,) the (.+)", en):
        titles.add(match[1])
    return titles


def _whole_titled_name(entity: Mapping[str, Any], name: str) -> bool:
    match = re.fullmatch(r"(?:“([^”]+)”|「([^」]+)」)(.+)", normalize_query(entity.get("name_zh") or ""))
    return bool(match and (match[1] or match[2]) + match[3] == name)


def _title_subject(
    repo: Any, name: str, content_scope: ContentScope, *, allow_title_only: bool,
) -> tuple[str, tuple[str, ...], bool]:
    lookup = getattr(repo, "find_name_contains", None)
    if not callable(lookup):
        return name, (), False
    for abbreviated in (False, True):
        clue = _ROLE_SUFFIX.sub("", name).strip() if abbreviated else name
        if abbreviated and clue == name:
            break
        if match := re.fullmatch(r"“([^”]+)”|「([^」]+)」|the (.+)", clue):
            clue = next(value for value in match.groups() if value)
        if len(clue) < 2:
            break
        # Quotes divide a title from its personal name in the index. Retrieve by
        # the title prefix, then compare the entire pair before accepting anyone.
        joined = clue == name and re.fullmatch(r"[\u4e00-\u9fff]{2}[\u4e00-\u9fffa-z·]{1,22}", clue)
        if not allow_title_only and not joined:
            break
        found = lookup(clue[:2] if joined else clue, limit=33, entity_types=_PERSON_TYPES, content_scope=content_scope)
        if len(found) >= 33:
            break
        matches = []
        for row in found:
            entity = row.get("entity") or {}
            if not ((joined and _whole_titled_name(entity, clue))
                    or (allow_title_only and clue in _formal_titles(entity))):
                continue
            if (entity.get("entity_id") != row.get("entity_id") or entity.get("build_id") != repo.build_id
                    or entity.get("entity_type") not in _PERSON_TYPES or not _fact_sources(entity.get("source_refs"))
                    or not content_scope_allows(entity.get("is_dlc"), content_scope)):
                return name, (), False
            matches.append(row["entity_id"])
        if matches:
            return clue, tuple(matches), abbreviated
    return name, (), False


def _named_allegiance_edges(
    repo: Any, records: Mapping[str, Any], scope: Mapping[str, Any], content_scope: ContentScope,
) -> dict[str, list[Mapping[str, Any]]]:
    """Verify both names against this edition, after selecting only outgoing direct facts."""
    edges = [
        row for subject in scope["subject_ids"] for row in records.get(subject, ())
        if row.get("build_id") == repo.build_id and row.get("source_entity_id") == subject
        and relation_endpoint(row, scope) and _fact_sources(row.get("source_refs"))
    ]
    if not edges or not callable(getattr(repo, "get_entities_many", None)):
        return {}
    endpoints = {row[key] for row in edges for key in ("source_entity_id", "target_entity_id")}
    people = {
        eid: entity for eid, entity in repo.get_entities_many(endpoints).items()
        if entity.get("entity_id") == eid and entity.get("build_id") == repo.build_id
        and entity.get("entity_type") in _PERSON_TYPES and _fact_sources(entity.get("source_refs"))
        and content_scope_allows(entity.get("is_dlc"), content_scope)
    }
    title = scope["target_title"]
    wanted = _WITCH_TITLES if title in _WITCH_TITLES else {title}
    selected: dict[str, list[Mapping[str, Any]]] = {}
    for row in edges:
        source, target = row["source_entity_id"], row["target_entity_id"]
        if source in people and target in people and wanted.intersection(_formal_titles(people[target])):
            selected.setdefault(source, []).append(row)
    return selected


def _field_sources(row: Mapping[str, Any], field: str) -> set[tuple[str, str]]:
    evidence = [item for item in row.get("field_evidence") or ()
                if item.get("field_path") == field and item.get("evidence_id")
                and item.get("level") in {"guide", "reviewed_derivation", "game_script"}]
    if len(evidence) != 1:
        return set()
    return _fact_sources(row.get("source_refs")) & _fact_sources(evidence[0].get("source_refs"))


@dataclass(frozen=True, slots=True)
class QuestStep:
    quest_id: str
    stage_id: str
    scope: str
    sources: set[tuple[str, str]]


def verified_quest_step(repository: Any, entity_id: str, order: int, scope: str) -> QuestStep | None:
    """Use the reader's display order. A terminal step such as s99 may actually be step nine."""
    if (type(order) is not int or not 1 <= order <= 1000 or getattr(repository, "public_only", None) is not False
            or getattr(repository, "is_mod_guide", False) or not entity_id.startswith("er:npc:")):
        return None
    try:
        if repository.questline_status_for_character(entity_id) != "available":
            return None
        quests = repository.questlines_for_character(entity_id, limit=2)
        if len(quests) != 1:
            return None
        quest = quests[0]
        quest_id = quest.get("quest_id") or ""
        owner_sources = _field_sources(quest, "character_entity_ids")
        if (not re.fullmatch(r"er:quest:[a-z0-9][a-z0-9._-]*", quest_id) or not owner_sources
                or quest.get("build_id") != repository.build_id or entity_id not in quest.get("character_entity_ids", ())
                or quest.get("visibility") not in {"public_only", "local_only"}
                or quest.get("scope") not in {"base_game", "dlc"}
                or scope not in ("all", "base" if quest["scope"] == "base_game" else "dlc")):
            return None
        stages = repository.quest_stages_for_quest(quest_id)
        if len(stages) < order or len(stages) >= 1000:
            return None
        seen = set()
        for index, stage in enumerate(stages, 1):
            sid = stage.get("stage_id") or ""
            if (stage.get("build_id") != repository.build_id or stage.get("quest_id") != quest_id
                    or stage.get("visibility") not in {"public_only", "local_only"}
                    or type(stage.get("display_order")) is not int or stage["display_order"] != index
                    or sid in seen or not re.fullmatch(re.escape(quest_id) + r":stage:[a-z0-9][a-z0-9._-]*", sid)):
                return None
            seen.add(sid)
        selected = stages[order - 1]
        sources = _field_sources(selected, "display_order")
        if sources and (selected.get("title_zh") or selected.get("title_en")):
            return QuestStep(quest_id, selected["stage_id"], quest["scope"], sources | owner_sources)
    except (AttributeError, TypeError, ValueError, KeyError, OSError, sqlite3.Error, RepositoryVersionError):
        return None
    return None


def numbered_quest_rows(
    plan: QueryPlan, repository: Any, rows: Any,
) -> tuple[Mapping[str, Any], ...]:
    subjects = plan.diagnostics.get("questline_subject_ids") or ()
    relevant = [row for row in rows or () if isinstance(row, Mapping) and row.get("entity_id") in subjects]
    owners = {row["entity_id"] for row in relevant}
    if len(owners) != 1:
        return ()
    step = verified_quest_step(repository, owners.pop(), plan.diagnostics["quest_step_order"], plan.content_scope)
    if not step:
        return ()
    matches = [row for row in relevant if row.get("stage_id") == step.stage_id]
    if len(matches) != 1:
        return ()
    row = matches[0]
    if (row.get("build_id") != repository.build_id or row.get("quest_id") != step.quest_id
            or row.get("scope") != step.scope or row.get("visibility") not in {"public_only", "local_only"}
            or "quest_stage.title" not in (row.get("projection_fields") or ())
            or not step.sources <= _fact_sources(row.get("source_labels"))):
        return ()
    return (row,)


def _unsupported_allegiance(text: str) -> bool:
    # A question about an object that follows a target may describe a homing spell.
    if (re.search(r"谁|哪(?:一)?(?:[位名]|[个些](?:人|角色))", text)
            or re.search(rf"(?:{_SERVE}|为|向).{{0,24}}哪(?:一)?[个些]", text)):
        person = r"[\u4e00-\u9fff·“”「」]{1,24}"
        predicate = rf"(?:{_SERVE}|为{person}{_DUTY}|为{_WHICH_TITLE}服务|向{person}效忠)"
        extra = r"(?:并且?|且|同时|还|又|以及|但|而|或|、)"
        return bool(re.search(rf"(?:(?:没有|不再|不曾|从未|没|未|不)(?:在|是)?|{extra}){predicate}", text)
                    or re.search(rf"{predicate}(?:的(?:主人|对象)?)?(?:不是|{extra}.+)", text)
                    or re.search(rf"{predicate}{person}[,，]?(?:并|同时|以及|但|、).+", text))
    # “Serve as” and “which spells follow …” are not questions about loyalty.
    if not (re.match(rf"(?:whom?|{_EN_TITLE} do(?:es)?(?:n['’]t)?) ", text)
            or re.search(r"\b(?:serves?|follows?) (?:whom?|which|what)\b", text)):
        return False
    verb = r"\b(?:serve[sd]?|follow(?:s|ed)?|allegiance|fealty)\b(?! as\b)"
    return bool(re.search(verb, text) and re.search(
        rf"\b(?:not|never)\b|n['’]t\b|{verb}(?: [\w’'-]+){{0,6}},? (?:and|or|but)\b|\b(?:and|or|but) {verb}", text,
    ))


def focus_character_request(plan: QueryPlan, request: SearchRequest, structured: StructuredRetriever | None) -> QueryPlan:
    if (not request.automatic_conditions or "question" in request.ignored_conditions or plan.request is None
            or explicit_conditions(request) or plan.skill is not None or plan.diagnostics.get("question_stopped")):
        return plan
    if structured is None:
        return plan
    conditions = plan.diagnostics.get("query_conditions") or {}
    if any(conditions.get(k) for k in ("equipment", "route", "branches", "clauses", "preferences")):
        return plan
    lookup = getattr(getattr(structured, "repository", None), "find_alias_matches", None)
    if not callable(lookup):
        return plan
    text = request.query.strip().rstrip("?？。!！").strip()
    if re.search(r"侍奉|追随|效忠|效命|效力|服务", text):
        compact = _CJK_GAP.sub("", text)
        if compact != text and lookup(text, limit=1):
            return plan
        text = compact
    if _unsupported_allegiance(text):
        if lookup(text, limit=1):
            return plan
        return question_notice(
            plan, "clarify",
            message="只能核对直接效忠关系。请单独查询谁效忠谁，或按原句搜索。",
            message_en="Only direct allegiance can be verified. Ask who serves whom or search the original text.",
        )
    if conditions.get("issues"):
        return plan
    step = numbered_quest(request)
    child = _CHILD_QUESTION.fullmatch(text)
    described = next((m for pattern in _DESCRIBED_ALLEGIANCE if (m := pattern.fullmatch(text))), None)
    if step:
        role = ""
        name, order = step
    elif child:
        role = "parents"
        name = next(value.strip() for value in child.groups() if value)
    elif described:
        role = "allegiance"
        name = described["name"].strip()
    else:
        for role, rule in _ROLES.items():
            if match := rule.pattern.fullmatch(text):
                break
        else:
            role = ""
            match = _QUEST.fullmatch(text)
        if not match:
            return plan
        name = next(value.strip() for value in match.groups() if value)
    if lookup(text, limit=1):
        return plan
    types = _PERSON_TYPES if role else ("character",)
    aliases = lookup(name, limit=33, entity_types=types, content_scope=plan.content_scope)
    ids = tuple(dict.fromkeys(row["entity_id"] for row in aliases))
    abbreviated = False
    if role in ("allegiance", "followers") and not ids:
        name, ids, abbreviated = _title_subject(
            structured.repository, name, plan.content_scope, allow_title_only=bool(described),
        )
    identities = {structured.entity_metadata(eid).get("identity_id") or eid for eid in ids}
    if len(aliases) >= 33 or len(identities) != 1:
        # A single name must resolve to one character before selecting a direction.
        if not role and not step:
            return plan
        ids = ()
    # User filters apply to the result, independently of the named character's category.
    result_types = tuple(t for t in types if not request.entity_types or t in request.entity_types)
    allowed = request.allowed_entity_ids
    if not ids or not result_types or (step and order < 1):
        allowed = frozenset()
    elif not role:
        allowed = frozenset(ids) if allowed is None else allowed.intersection(ids)
    conditions = dict(conditions)
    conditions.pop("question", None)
    label = {"id": "question", "label": _ROLES[role].label if role else "人物支线",
             "label_en": _ROLES[role].label_en if role else "Character questline"}
    focus = {"relation_scope": {"role": role, "subject_ids": ids}} if role else {"questline_subject_ids": ids}
    if child:
        focus["include_child_endpoint"] = True
    if described:
        focus["relation_scope"]["target_title"] = described["title"]
        label.update(label="直接效忠关系", label_en="Direct allegiance")
        if abbreviated:
            label.update(label="按称号查效忠，附加身份未核实", label_en="Allegiance by title (extra role unverified)")
    channels = ("structured",) if role else ("exact",)
    if step:
        label.update(label=f"支线第 {order} 步", label_en=f"Quest step {order}")
        focus["quest_step_order"] = order
        # Only the exact, verified quest projection can satisfy a numbered step.
        channels = ()
    conditions["applied"] = [*conditions.get("applied", ()), label]
    scoped = replace(plan.request, query=name, allowed_entity_ids=allowed, entity_types=result_types,
                     semantic_queries=(), filters=request.filters)
    return replace(
        plan, request=scoped, intent=QueryIntent.RELATIONSHIP if role else QueryIntent.ENTITY_DETAIL,
        keywords=(name,), anchor=name, entity_types=scoped.entity_types, filters=request.filters,
        relationship_enabled=bool(role), channels=channels,
        entity_anchor_ids=() if role else ids, form_anchor_ids=(), identity_anchor_ids=(),
        coverage_passes=(), fallback=False, matched_rules=(*plan.matched_rules, role or "questline_subject_ids"),
        diagnostics={**plan.diagnostics, **focus, "query_conditions": conditions,
                     "focused_question": True, "descriptive_context": False},
    )


def confirmed_relation(row: Mapping[str, Any]) -> bool:
    return bool(row.get("relationship_id") and row.get("source_entity_id") and row.get("target_entity_id")
                and row["source_entity_id"] != row["target_entity_id"] and row.get("evidence")
                and row.get("certainty") == "confirmed" and row.get("assertion_type") == "direct_fact")


def relation_endpoint(row: Mapping[str, Any], scope: Mapping[str, Any]) -> str | None:
    """Select the other person from a single reviewed edge in the requested direction."""
    role = _ROLES.get(scope.get("role", ""))
    subjects = scope.get("subject_ids") or ()
    if not role or not confirmed_relation(row):
        return None
    source, target = row["source_entity_id"], row["target_entity_id"]
    if (source in subjects) == (target in subjects):
        return None
    kind = row.get("relationship_type")
    if row.get("directionality") == "symmetric" and kind in role.symmetric:
        return target if source in subjects else source
    if row.get("directionality") == "directed":
        if source in subjects and kind in role.outgoing:
            return target
        if target in subjects and kind in role.incoming:
            return source
    return None


def relation_results(row: Mapping[str, Any], diagnostics: Mapping[str, Any]) -> tuple[str, ...]:
    """Specific relationship descriptions trace both people. Plain role queries return the other person."""
    scope = diagnostics.get("relation_scope") or {}
    other = relation_endpoint(row, scope)
    if not other:
        return ()
    if ((scope["role"] == "parents" and diagnostics.get("include_child_endpoint"))
            or (scope["role"] == "allegiance" and scope.get("target_title"))):
        return other, row["source_entity_id"]
    return (other,)


def relationship_candidates(plan: QueryPlan, structured: StructuredRetriever) -> tuple[Candidate, ...]:
    assert plan.request is not None
    scope = plan.diagnostics["relation_scope"]
    subjects = scope["subject_ids"]
    repo = structured.repository
    records = repo.relations_for_entities(subjects)
    if scope.get("target_title"):
        records = _named_allegiance_edges(repo, records, scope, plan.request.content_scope)
    allowed = structured.eligible_entity_ids(plan.request)
    matches = {}
    for subject in subjects:
        for row in records.get(subject, ()):
            if (not _fact_sources(row.get("source_refs")) or row.get("build_id") != repo.build_id
                    or subject not in (row.get("source_entity_id"), row.get("target_entity_id"))):
                continue
            for eid in relation_results(row, plan.diagnostics):
                if eid not in allowed:
                    continue
                entity_type = structured.entity_metadata(eid).get("entity_type")
                if entity_type not in plan.request.entity_types:
                    continue
                key = row["relationship_id"]
                matches[key, eid] = Candidate(
                    entity_id=eid, channel="structured", matched_fields=("relationship",), raw_score=100.0,
                    evidence_ids=(key,), build_id=repo.build_id, reasons=(f"正式关系记录命中: {key}",),
                    diagnostics={"entity_type": entity_type, "relation_layer": "direct", "confirmed_relation": True,
                                 "relationship_ids": (key,), "required_relationship_ids": (key,),
                                 "relation_endpoints": (row["source_entity_id"], row["target_entity_id"]),
                                 "matched_terms": plan.keywords},
                )
    return tuple(matches[key] for key in sorted(matches))

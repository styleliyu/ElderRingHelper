"""Resolve user constraints before running the lexical and vector channels."""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
import re
from typing import Any, Literal

from elden_rag.application.acquisition_search import RouteMatches
from elden_rag.application.article_intents import focus_character_request
from elden_rag.application.character_titles import titled_character
from elden_rag.application.condition_candidates import find_configuration_matches
from elden_rag.application.configuration_search import (
    ConfigurationMatches, ConfigurationQuery, configuration_issue, restrict_equipment_subjects,
)
from elden_rag.application.described_lookup import _verified, bound_geography, described_lookup, summon_routes, war_lookup
from elden_rag.application.guide_conditions import (
    GuideNumericFilter, guide_configuration_issue, guide_numeric_remainder, guide_numeric_supported, guide_numeric_text,
)
from elden_rag.application.intent_routing import assist_question
from elden_rag.application.legendary_lookup import LEGENDARY_ARMAMENT_RULE, focus_legendary_armaments
from elden_rag.application.mod_fact_lookup import ReviewedAnswer
from elden_rag.application.requirement_queries import weapon_requirement_text
from elden_rag.application.search_facets import catalog_subtypes, equipment_projection
from elden_rag.application.search_projection import directional_place_lookup
from elden_rag.application.search_relationships import paired_relationship
from elden_rag.application.search_subjects import (
    explicit_conditions, focus_question, numbered_title, question_notice, quoted_subject,
)
from elden_rag.application.search_timing import SearchTiming
from elden_rag.application.skill_search import SkillMatches, focus_skill, skill_scope
from elden_rag.domain.weapon_scaling import ScalingUnavailable
from elden_rag.retrieval.base import SearchRequest, StructuredFilters, normalize_query, shared_game_search
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.described_spirits import summon_acquisition
from elden_rag.retrieval.description_target import unverified_name
from elden_rag.retrieval.equipment_language import asks_for_upgrade_source
from elden_rag.retrieval.intent import QueryIntent
from elden_rag.retrieval.intent_classifier import IntentClassifier
from elden_rag.retrieval.planner import QueryPlan, QueryPlanner
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.retrieval.structured import theme_relation
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT


_PLAYER_CONFIGURATION_ROWS = 4096
_ROW_BUDGET_BYTES = 2048
_TITLE_TYPES = {
    "武器": "weapon", "盾牌": "shield", "战技": "skill",
    "战灰": "ash_of_war", "魔法": "sorcery", "祷告": "incantation",
}


def add_notice(conditions: dict[str, Any], zh: str, en: str) -> None:
    """The player switches languages only when the two lists have matching positions."""
    conditions["notices"] = [*conditions.get("notices", ()), zh]
    conditions["notices_en"] = [*conditions.get("notices_en", ()), en]


@dataclass(frozen=True, slots=True)
class PreparedQuery:
    plan: QueryPlan
    conditions: dict[str, Any]
    retained_limit: int
    configurations: ConfigurationMatches | None = None
    routes: RouteMatches | None = None
    stopped: Literal["conditions", "configurations"] | None = None
    skills: SkillMatches | None = None
    guide_numeric: bool = False

    @property
    def form_boundary_ids(self) -> tuple[str, ...]:
        # Relationships also return the other endpoint of a matched form.
        return () if self.plan.relationship_enabled else self.plan.form_anchor_ids

    @property
    def condition_only(self) -> bool:
        plan = self.plan
        if self.skills is not None:
            return True
        return bool(self.configurations or self.routes or self.guide_numeric) and (
            only_condition_target(str(self.conditions.get("description") or ""))
            and (plan.diagnostics.get("condition_subject_ids") or not (
                plan.entity_anchor_ids or plan.form_anchor_ids or plan.identity_anchor_ids
            ))
            and not (plan.filters.theme or plan.filters.relation or plan.filters.subtype)
        )

    def for_configuration_pages(self, max_bytes: int) -> PreparedQuery:
        """Size only a player's structured equipment pass. The cache still measures actual bytes."""
        if (not self.configurations or not self.condition_only or self.routes or self.skills is not None
                or self.guide_numeric or self.plan.relationship_enabled or self.conditions.get("preferences")
                or any(atom["kind"] != "numeric" for branch in self.conditions.get("clauses", ()) for atom in branch)):
            return self
        # Reserve space for each identity's complete display allowance, including variants.
        rows = min(_PLAYER_CONFIGURATION_ROWS, max_bytes // _ROW_BUDGET_BYTES)
        limit = min(len(self.configurations.rows), rows // DISPLAY_LIMIT)
        return replace(self, retained_limit=limit) if limit > self.retained_limit else self


def _typed_title(
    plan: QueryPlan, request: SearchRequest, planner: QueryPlanner, structured: Any,
) -> QueryPlan | None:
    """Resolve a Chinese title and an adjacent type against the same local record."""
    if (not request.automatic_conditions or not request.allow_local_descriptions or planner.guide_text
            or request.ignored_conditions or request.require_all_terms or request.semantic_queries
            or explicit_conditions(request) or plan.relationship_enabled or plan.is_ambiguous or not plan.request
            or {"known_full_name", "scoped_name_lookup"} & set(plan.matched_rules)):
        return None
    text = request.query
    head, tail = _TITLE_TYPES.get(text[:2]), _TITLE_TYPES.get(text[-2:])
    if head and tail and len(plan.mention_matches) == 1:
        # A type word may be part of the title itself, as in 盾牌冲击战技.
        start, end = plan.mention_matches[0]["span"]
        head = head if end == len(text) else None
        tail = tail if start == 0 else None
    if bool(head) == bool(tail):
        return None
    kind = head or tail
    name = (text[2:] if head else text[:-2]).strip(" :")
    terms = plan.diagnostics.get("query_conditions") or {}
    if (not name or only_condition_target(name) or request.entity_types and kind not in request.entity_types
            or any(terms.get(k) for k in ("issues", "branches", "route", "clauses", "equipment", "preferences"))):
        return None
    repo = getattr(structured, "repository", None)
    find = getattr(repo, "find_entities_by_name", None)
    metadata = getattr(structured, "entity_metadata", None)
    if (not callable(find) or not callable(metadata) or getattr(repo, "public_only", None) is not False
            or getattr(repo, "is_mod_guide", False) or not getattr(repo, "build_id", None)):
        return None
    title = "战灰：" + name if kind == "ash_of_war" else name
    normalized_title = normalize_query(title)
    records = [row for row in find(title) if normalize_query(row.get("name_zh") or "") == normalized_title]
    verified = {}
    for row in records:
        eid = row.get("entity_id")
        owner = metadata(eid) if eid else {}
        if (owner.get("game_id") and owner.get("entity_type") and owner.get("build_id", repo.build_id) == repo.build_id
                and _verified(row, eid, repo.build_id, owner["entity_type"], plan.content_scope)
                and all(owner.get(k) == row.get(k) for k in ("entity_id", "game_id", "name_zh", "is_dlc"))):
            verified[eid] = owner["entity_type"]
    ids = frozenset(eid for eid, actual in verified.items() if actual == kind)
    if not ids:
        kinds = {row.get("entity_type") for row in records}
        if (kind, kinds) in (("shield", {"weapon"}), ("weapon", {"shield"})):
            if verified and plan.request.allowed_entity_ids is None:
                actual = "盾牌" if kind == "weapon" else "武器"
                return question_notice(plan, "clarify", message=f"当前库把「{name}」归为{actual}。请核对类型。")
        elif kind not in kinds:
            return None
        return question_notice(plan, "clarify", message="当前范围内无法核实这个名称和类型。")
    if plan.request.allowed_entity_ids is not None:
        ids &= plan.request.allowed_entity_ids
    lookup = planner.plan(replace(request, query=title, entity_types=(kind,), allowed_entity_ids=ids))
    return question_notice(replace(lookup, original_query=plan.original_query), "subject", subjects=(title,))


def _plan_query(
    request: SearchRequest, planner: QueryPlanner, detail: Any, classifier: IntentClassifier | None,
    vector: VectorRetriever | None, structured: Any = None,
) -> QueryPlan:
    plan = planner.plan(request)
    if (not planner.guide_text and request.automatic_conditions and "question" not in request.ignored_conditions
            and not request.semantic_queries and unverified_name(request.query)
            and not {"known_full_name", "scoped_name_lookup"}.intersection(plan.matched_rules)):
        return question_notice(
            plan, "clarify", message="当前库无法核实这个完整名称。请核对名称，或改用具体特征搜索。",
            message_en="This library could not confirm the full name. Check the name or describe the item.",
        )
    if not planner.guide_text and planner.mention_resolver is not None and (quoted := quoted_subject(plan, request)):
        return quoted
    if plan.skill is not None:
        return focus_skill(plan, request, guide=planner.guide_text is True)
    if not planner.guide_text and (pair := paired_relationship(plan, request, structured)):
        return pair
    if not planner.guide_text and (person := titled_character(plan, request, structured)):
        return person
    if (request.automatic_conditions and not planner.guide_text
            and not {"known_full_name", "scoped_name_lookup"} & set(plan.matched_rules)):
        text = weapon_requirement_text(request.query)
        if text != request.query:
            return replace(planner.plan(replace(request, query=text)), original_query=request.query)
    if exact := _typed_title(plan, request, planner, structured):
        return exact
    if "+" in plan.normalized_query and not planner.guide_text:
        if numbered := numbered_title(plan, request, planner.mention_resolver):
            return numbered
    if classifier is not None and (request.automatic_conditions or planner.guide_text is True):
        plan = assist_question(plan, request, classifier, vector)
        if plan.diagnostics.get("question_stopped"):
            return plan
    focused = focus_question(plan, request)
    subject = plan.diagnostics.get("named_weight_subject")
    if subject and not focused.diagnostics["query_conditions"].get("question"):
        # Manual filters can skip focusing. The owner restriction still needs a "search original text" action.
        return question_notice(focused, "subject", subjects=(subject,))
    if (focused.diagnostics.get("question_stopped")
            or (focused.diagnostics.get("query_conditions", {}).get("question") or {}).get("kind") == "partial"):
        return focused
    if war := war_lookup(plan, request, planner, structured):
        return war
    if not request.allow_local_descriptions:
        if not planner.guide_text and summon_acquisition(request.query):
            return question_notice(
                plan, "unsupported", message="公开目录无法核实这段描述。请直接搜索骨灰名称。",
                message_en="The public catalogue cannot verify that description. Search by spirit ash name.",
            )
        return focused
    if resolved := described_lookup(plan, request, planner, structured, detail):
        return resolved
    plan = focused
    if plan.diagnostics.get("focused_question"):
        return plan
    conditions = plan.diagnostics.get("query_conditions") or {}
    if (plan.request is not None and request.automatic_conditions and not request.ignored_conditions
            and not request.require_all_terms and not request.semantic_queries and not explicit_conditions(request)
            and not plan.is_ambiguous and not plan.relationship_enabled and not planner.guide_text
            and not {"known_full_name", "scoped_name_lookup"} & set(plan.matched_rules)
            and not any(conditions.get(k) for k in ("issues", "route", "branches", "equipment", "clauses", "preferences"))
            and (not request.entity_types or "location" in request.entity_types)
            and bound_geography(getattr(structured, "repository", None), detail)):
        place = directional_place_lookup(plan, detail)
        if place is not None:
            entity_id, name = place
            lookup = planner.plan(replace(request, query=name, content_scope=plan.content_scope,
                                          allowed_entity_ids=frozenset((entity_id,))))
            plan = replace(lookup, original_query=plan.original_query, diagnostics={
                **lookup.diagnostics, "query_conditions": plan.diagnostics["query_conditions"],
                "directional_place_match": entity_id,
            })
    return plan


def _weapon_scope(
    plan: QueryPlan, conditions: dict[str, Any], request: SearchRequest, detail: Any, *, repository: Any = None,
) -> QueryPlan:
    reader = equipment_projection(request, repository, detail)
    return _subtype_scope(plan, conditions, conditions.get("weapon_types"), request.manual_weapon_types,
                          reader, "eligible_weapon_types", "武器类型",
                          prefiltered=_prefiltered(request, repository, detail, reader))


def _prefiltered(request: SearchRequest, repository: Any, detail: Any, reader: Any) -> bool:
    """A caller without a second projection may supply its own local member set."""
    return (request.allowed_entity_ids is not None and request.allow_local_descriptions
            and getattr(repository, "public_only", False) is not True
            and (detail is None or repository is None or catalog_subtypes(repository, reader)))


def _subtype_scope(
    plan: QueryPlan, conditions: dict[str, Any], automatic: list[Any] | None,
    manual: tuple[Any, ...], reader: Any, method: str, label: str, *, prefiltered: bool,
) -> QueryPlan:
    if not (automatic or manual) or plan.request is None or conditions.get("issues"):
        return plan
    if not automatic and prefiltered:
        return plan
    selected = [kind for kind in automatic if kind in manual] if manual and automatic else list(automatic or manual)
    if not selected:
        conditions["issues"] = [f"输入中的{label}与手动选择冲突，请调整其中一项。"]
        return plan
    matcher = getattr(reader, method, None)
    eligible = matcher(selected) if callable(matcher) else None
    if eligible is None:
        conditions["issues"] = [f"当前资料无法可靠核对该{label}，请移除这项筛选或改用名称查找。"]
        return plan
    if plan.request.allowed_entity_ids is not None:
        eligible &= plan.request.allowed_entity_ids
    return replace(plan, request=replace(plan.request, allowed_entity_ids=eligible))


def _equipment_subject_scope(
    plan: QueryPlan, conditions: dict[str, Any], subjects: tuple[str, ...], structured: Any,
) -> QueryPlan:
    request = plan.request
    if request is None or "equipment:subject" in request.ignored_conditions:
        return plan
    mentions = tuple(plan.diagnostics.get("condition_subject_mentions") or plan.mention_matches)
    eligible = restrict_equipment_subjects(request, structured, subjects, mentions)
    names = list(plan.diagnostics["condition_subject_names"])
    conditions["equipment_subjects"] = names
    label = {
        "id": "equipment:subject",
        "label": "只核对" + "、".join(f"「{name}」" for name in names),
        "label_en": "Check only " + ", ".join(f"“{name}”" for name in names),
    }
    conditions["applied"] = [label, *conditions.get("applied", ())]
    if not eligible:
        add_notice(conditions, "指定装备不在当前筛选范围内。", "The named equipment is outside the selected filters.")
    return replace(plan, request=replace(request, allowed_entity_ids=eligible),
                   diagnostics={**plan.diagnostics, "query_conditions": conditions})


def guide_zero_filter(request: SearchRequest) -> bool:
    """Absence is a numeric filter even when a guide query contains no digits."""
    if not request.automatic_conditions or not re.search(
        r"不|无|没|非|禁|拒绝|排除|别|\b(?:no|never|neither|without|zero|excluding|exclude)\b", request.query, re.I,
    ):
        return False
    parsed = parse_conditions(guide_numeric_text(request.query), ignored=request.ignored_conditions)
    return bool(set(parsed.entity_types) & {"weapon", "shield"}) and any(
        atom.field.startswith(("status_buildup.", "requirements."))
        and atom.operator in {"eq", "not_gt"} and atom.value == 0
        for branch in parsed.branches for atom in branch
    )


def _guide_numeric_scope(
    plan: QueryPlan, request: SearchRequest, conditions: dict[str, Any],
    matcher: GuideNumericFilter, structured: Any,
) -> tuple[QueryPlan, bool]:
    if (not request.automatic_conditions or not conditions.get("branches") or plan.request is None
            or request.numeric_conditions or request.condition_branches
            or conditions.get("equipment") or request.filters.values()):
        return plan, False
    matches = matcher(conditions, plan.request.entity_types) if guide_numeric_supported(plan, conditions) else None
    if matches is None:
        conditions.update(
            issues=["当前图鉴无法在所选类别中核实全部条件。请调整筛选条件，或关闭自动识别后搜索原文。"],
            issues_en=["This guide cannot verify every condition for the selected types. "
                       "Adjust the filters or disable automatic conditions to search the text."],
        )
        return plan, False
    eligible = matches & structured.eligible_entity_ids(plan.request)
    if not eligible:
        add_notice(conditions, "没有已核实的图鉴条目满足这些条件。", "No verified guide entries meet these conditions.")
    return replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                   diagnostics={**plan.diagnostics, "query_conditions": conditions,
                                "numeric_eligible_count": len(eligible)}), True


def _guide_numeric_retrieval(plan: QueryPlan, conditions: dict[str, Any], planner: QueryPlanner) -> QueryPlan:
    """Search remaining words normally, keeping the verified range and its condition chips."""
    assert plan.request is not None and plan.request.allowed_entity_ids is not None
    text = guide_numeric_remainder(conditions["description"], has_type=bool(conditions.get("entity_types")))
    if not text or plan.mention_matches:
        return plan
    # The numeric part has already been proved. Asking for the comparison to
    # occur in prose as well would reject even exact keyword matches.
    residual = planner.plan(replace(plan.request, query=text, automatic_conditions=False))
    if residual.request is None or residual.is_empty:
        return plan
    eligible = plan.request.allowed_entity_ids
    if residual.request.allowed_entity_ids is not None:
        eligible &= residual.request.allowed_entity_ids
    return replace(
        residual, original_query=plan.original_query,
        request=replace(residual.request, allowed_entity_ids=eligible),
        diagnostics={**residual.diagnostics, "query_conditions": conditions, "numeric_eligible_count": len(eligible)},
    )


def _theme_scope(
    plan: QueryPlan, request: SearchRequest, conditions: dict[str, Any], planner: QueryPlanner, structured: Any,
) -> QueryPlan:
    if plan.request is None or conditions.get("issues"):
        return plan
    if plan.relationship_enabled and (
        conditions.get("equipment_subjects") or plan.diagnostics.get("named_weight_subject")
    ):
        # The relation must hold on a single tag of the named owner. A related entity cannot prove its weight.
        owners = plan.request.allowed_entity_ids
        match = getattr(structured, "matching_theme_facts", None)
        eligible = frozenset()
        if request.filters.theme and request.filters.relation and callable(match):
            eligible = frozenset(eid for eid in owners or () if match(plan.request, eid))
        if not eligible and owners != frozenset():
            conditions.update(
                issues=["无法在指定装备上同时核实所选主题和关系，请调整筛选条件或分别查询。"],
                issues_en=["Cannot verify the selected theme and relation on the named equipment. "
                           "Adjust the filters or search separately."],
            )
        return replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                       intent=QueryIntent.THEME, relationship_enabled=False,
                       diagnostics={**plan.diagnostics, "query_conditions": conditions})
    if (plan.filters.stat_field and not request.filters.stat_field and planner.status_is_theme_name(plan)
            and structured.eligible_theme_entities(plan.request, StructuredFilters(theme=plan.filters.theme))):
        # A dataset without a matching theme keeps its existing search route.
        filters = replace(plan.filters, stat_field=None)
        plan = replace(plan, filters=filters, request=replace(plan.request, filters=filters))
    selected = request.filters
    shared = shared_game_search(request, getattr(structured, "repository", None))
    if shared and not selected.relation and (inferred := plan.diagnostics.get("inferred_theme")):
        selected = replace(selected, theme=selected.theme or inferred[0], relation=inferred[1])
    if not (selected.theme or selected.subtype or shared and theme_relation(selected.relation)):
        return plan
    eligible = structured.eligible_theme_entities(plan.request, selected)
    if eligible is None:
        return plan
    if not eligible:
        add_notice(conditions, "当前范围内没有已核实符合所选主题的词条。",
                   "No entry in this scope has a verified match for the selected theme.")
    return replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                   diagnostics={**plan.diagnostics, "query_conditions": conditions})


def _route_scope(
    plan: QueryPlan, conditions: dict[str, Any], request: SearchRequest,
    retrievers: dict[str, Any], timing: SearchTiming,
) -> tuple[QueryPlan, RouteMatches | None]:
    routes = None
    if plan.request is not None and not conditions.get("issues"):
        route_started = timing.begin()
        try:
            route_query = RouteQuery.from_request(request, conditions.get("route") or {})
        except ValueError as exc:
            conditions["issues"] = [*conditions.get("issues", ()), str(exc)]
        else:
            if route_query is not None:
                routes = RouteMatches.find(route_query, plan.request, retrievers["structured"])
                plan = replace(plan, request=replace(plan.request, allowed_entity_ids=frozenset(routes.by_owner)))
                if not routes.by_owner:
                    add_notice(conditions, "没有一条有来源的获取记录同时满足全部路线条件。",
                               "No documented acquisition route meets all of these conditions.")
        timing.end_sub("configuration_filtering", "acquisition", route_started)
    if conditions.get('issues') or routes is not None:
        plan = replace(plan, diagnostics={**plan.diagnostics, 'query_conditions': conditions})
    return plan, routes


def prepare_query(
    request: SearchRequest,
    *,
    planner: QueryPlanner,
    detail: Any,
    retrievers: dict[str, Any],
    player_results_enabled: bool,
    timing: SearchTiming,
    classifier: IntentClassifier | None = None,
    vector: VectorRetriever | None = None,
    allow_full_text: bool = True,
    reviewed: ReviewedAnswer | None = None,
    guide_numeric_filter: GuideNumericFilter | None = None,
) -> PreparedQuery:
    planning_started = timing.begin()
    if not allow_full_text and request.allow_local_descriptions and not planner.guide_text:
        request = replace(request, allow_local_descriptions=False)
    planning_request = request
    if request.verified_place and not planner.guide_text:
        planning_request = replace(request, query=request.verified_place.title, entity_types=("location",))
    if planner.guide_text is True and guide_numeric_filter and request.automatic_conditions and not reviewed:
        text = guide_numeric_text(request.query)
        if text != request.query:
            planning_request = replace(request, query=text)
    plan = reviewed.plan(request, planner) if reviewed else _plan_query(
        planning_request, planner, detail, classifier, vector, retrievers.get("structured"),
    )
    repository = getattr(retrievers.get("structured"), "repository", None)
    weapon_scope = partial(_weapon_scope, repository=repository)
    equipment = equipment_projection(request, repository, detail) if not planner.guide_text else detail
    verified_summon = (
        plan.diagnostics.get("described_subject") == "spirit_ash" and plan.request is not None
        and plan.request.entity_types == ("spirit_ash",) and len(plan.request.allowed_entity_ids or ()) == 1
    )
    if not reviewed and planner.guide_text is not True and not verified_summon and not plan.diagnostics.get("relation_scope"):
        plan = focus_character_request(plan, request, retrievers.get("structured"))
        if allow_full_text:
            plan = focus_legendary_armaments(plan, request, retrievers.get("structured"), detail, weapon_scope)
    if planning_request is not request:
        plan = replace(plan, original_query=request.query)
    timing.end("planning", planning_started)
    configurations_started = timing.begin()
    if not allow_full_text and not plan.diagnostics.get("question_stopped") and any(
        atom["kind"] == "effect" for clause in plan.diagnostics.get("query_conditions", {}).get("clauses", ())
        for atom in clause
    ):
        plan = question_notice(
            plan, "unsupported", message="公开目录无法按描述核实这一效果。请改用名称或数值筛选。",
            message_en="The public catalogue cannot verify this effect from descriptions. Try a name or stat filter.",
        )
    conditions = dict(plan.diagnostics.get('query_conditions') or {})
    if plan.diagnostics.get("question_stopped"):
        timing.end("configuration_filtering", configurations_started)
        return PreparedQuery(plan, conditions, request.limit, stopped="conditions")
    configuration_query = None
    guide_numeric = False
    if planner.guide_text is True and not conditions.get("issues"):
        if guide_numeric_filter is not None:
            plan, guide_numeric = _guide_numeric_scope(
                plan, request, conditions, guide_numeric_filter, retrievers["structured"],
            )
        if not guide_numeric and not conditions.get("issues") and (issue := guide_configuration_issue(request, conditions)):
            conditions.update(issues=[issue[0]], issues_en=[issue[1]])
    subjects = tuple(plan.diagnostics.get("condition_subject_ids") or ())
    bounded = request.filters.stat_min is not None or request.filters.stat_max is not None
    # Manual bounds must not consult private structured rows via either the
    # legacy min/max inputs or the newer list of predicates.
    if (not planner.guide_text and isinstance(repository, ReadOnlyRepository) and shared_game_search(request, repository)
            and (bounded or request.numeric_conditions or request.condition_branches)):
        plan = question_notice(
            plan, "unsupported", message="公开目录无法核验这组数值，请移除数值条件后按名称查询。",
            message_en="The public catalogue cannot verify these values. Remove the bounds to search by name.",
        )
        timing.end("configuration_filtering", configurations_started)
        return PreparedQuery(plan, plan.diagnostics["query_conditions"], request.limit, stopped="conditions")
    numeric_subject = bounded and bool(
        plan.skill or subjects or not planner.guide_text and getattr(repository, "public_only", False) is True
    )
    if not guide_numeric and (conditions.get("branches") or conditions.get("equipment") or request.numeric_conditions or numeric_subject
            or request.condition_branches) and plan.request is not None:
        try:
            configuration_query = ConfigurationQuery.from_request(plan.request, conditions)
        except ValueError as exc:
            conditions["issues"] = [*conditions.get("issues", ()), str(exc)]
    if ((conditions.get("armor_slots") or request.manual_armor_slots)
            and (conditions.get("weapon_types") or request.manual_weapon_types)):
        conditions["issues"] = [*conditions.get("issues", ()), "防具部位与武器类型冲突，请调整其中一项。"]
    if not guide_numeric:
        if LEGENDARY_ARMAMENT_RULE not in plan.matched_rules:
            plan = weapon_scope(plan, conditions, request, detail)
        plan = _subtype_scope(plan, conditions, conditions.get("armor_slots"), request.manual_armor_slots,
                              equipment, "eligible_armor_slots", "防具部位",
                              prefiltered=_prefiltered(request, repository, detail, equipment))
    if (subjects and (configuration_query or guide_numeric) and plan.request is not None and not conditions.get("issues")
            and plan.skill is None):
        plan = _equipment_subject_scope(plan, conditions, subjects, retrievers["structured"])
    skills = None
    if plan.skill is not None and not conditions.get("issues"):
        plan, skills = skill_scope(plan, equipment, retrievers["structured"], guide=planner.guide_text is True)
        conditions = dict(plan.diagnostics["query_conditions"])
        if plan.diagnostics.get("question_stopped") or not skills:
            timing.end("configuration_filtering", configurations_started)
            return PreparedQuery(plan, conditions, request.limit, stopped="conditions")
    plan = _theme_scope(plan, request, conditions, planner, retrievers.get("structured"))
    if verified_summon and (source := summon_acquisition(request.query)):
        routes = summon_routes(source, plan, retrievers["structured"], detail)
        if routes is not None:
            plan = replace(plan, intent=QueryIntent.ACQUISITION, channels=("exact", "structured"))
        else:
            # An inferred method that lacks its own route must not appear as an applied filter.
            if conditions.pop("route", None):
                conditions["applied"] = [item for item in conditions["applied"] if item["id"] != "route:method"]
            add_notice(conditions, "已找到对应骨灰，尚未核实符合条件的获取路线。可打开词条查看已有线索。",
                       "We found the spirit ash. We could not verify a matching route. Open the entry for clues.")
            plan = replace(plan, diagnostics={**plan.diagnostics, "query_conditions": conditions})
    else:
        plan, routes = _route_scope(plan, conditions, request, retrievers, timing)
    if plan.is_empty or conditions.get("issues") or (
        plan.request is not None and plan.request.allowed_entity_ids == frozenset()
    ):
        timing.end("configuration_filtering", configurations_started)
        return PreparedQuery(plan, conditions, request.limit, stopped="conditions")

    assert plan.request is not None
    if guide_numeric:
        plan = _guide_numeric_retrieval(plan, conditions, planner)
    matched = None
    if configuration_query:
        # Armor stats live in the structured rows. The separate equipment
        # projection covers only weapons, shields and ammunition.
        projection = equipment
        if (not hasattr(detail, "manifest") and request.allow_local_descriptions
                and getattr(repository, "public_only", False) is not True
                and getattr(detail, "public_only", False) is not True
                and getattr(detail, "_closed", False) is not True):
            # An in-process matcher without a mounted projection is local only.
            projection = detail
        matched = ConfigurationMatches(configuration_query, None if plan.entity_types == ("armor",) else projection)
        try:
            find_configuration_matches(matched, plan.request, retrievers["structured"])
        except ScalingUnavailable as error:
            zh, en = configuration_issue(error)
            conditions.update(issues=[zh], issues_en=[en])
            plan = replace(plan, diagnostics={**plan.diagnostics, "query_conditions": conditions})
            timing.end("configuration_filtering", configurations_started)
            return PreparedQuery(plan, conditions, request.limit, stopped="conditions")
        eligible = frozenset(matched.rows)
        plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                       diagnostics={**plan.diagnostics, "numeric_eligible_count": len(eligible)})
        level = configuration_query.selected.get("upgrade_level")
        if not eligible:
            timing.end("configuration_filtering", configurations_started)
            if conditions.get("equipment_subjects") and type(level) is int:
                add_notice(conditions, f"当前条件下，指定装备没有可核实的 +{level} 配置。",
                           f"No verified configuration at +{level} matches this equipment. Check the level or filters.")
            elif conditions.get("equipment_subjects"):
                add_notice(conditions, "没有可核实的配置同时满足这些条件。",
                           "No verified configuration meets all of these conditions.")
            else:
                add_notice(conditions, "没有符合全部条件的词条，请调整筛选条件。",
                           "No entries meet all of these conditions. Try adjusting the filters.")
            return PreparedQuery(plan, conditions, request.limit, stopped="configurations")
        if level is not None and conditions.get("equipment_subjects") and asks_for_upgrade_source(plan.normalized_query):
            add_notice(conditions, "未核实获取时的强化等级。",
                       "The upgrade level selects a configuration. It does not establish the level at acquisition.")
    elif plan.filters.stat_min is not None or plan.filters.stat_max is not None:
        eligible = retrievers["structured"].eligible_numeric_entities(plan.request)
        plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                       diagnostics={**plan.diagnostics, "numeric_eligible_count": len(eligible)})
    timing.end('configuration_filtering', configurations_started)
    retained_limit = 80 if player_results_enabled and plan.diagnostics.get('descriptive_context') else request.limit
    plan = replace(plan, request=replace(plan.request, limit=max(request.limit, retained_limit)))
    return PreparedQuery(plan, conditions, retained_limit, matched, routes, skills=skills, guide_numeric=guide_numeric)

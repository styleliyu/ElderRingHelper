"""A numeric constraint must still target the equipment named by the player."""

from functools import partial
from types import SimpleNamespace

import pytest

from elden_rag.application.configuration_search import restrict_equipment_subjects
from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_timing import SearchTiming
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


SWORD, HAMMER, OTHER = "demo:weapon:1", "demo:weapon:2", "demo:weapon:3"
ENTITIES = {
    eid: dict(entity_id=eid, entity_type="weapon", name_zh=zh, name_en=en)
    for eid, zh, en in (
        (SWORD, "寒铁大剑", "Cold Iron Blade"), (HAMMER, "玄武战锤", "Black Hammer"), (OTHER, "霜鸣", "Frost Bell"),
    )
}
WEIGHTS = {SWORD: 4, HAMMER: 11, OTHER: 2}


class Gear:
    def eligible_entity_ids(self, request):
        return frozenset(eid for eid in ENTITIES if (
            (request.content_scope != "dlc" or eid == OTHER)
            and (request.allowed_entity_ids is None or eid in request.allowed_entity_ids)
            and (not request.entity_types or "weapon" in request.entity_types)
        ))

    def entity_metadata(self, eid):
        return ENTITIES[eid]

    def matching_configurations(self, request, branches):
        return {}


def _detail():
    records = {
        eid: ({"entity_id": eid, "context": "shared", "detail_kind": "weapon",
               "computed": {"equipment": {"rows": [
                   {"weight": weight, "affinity": "standard", "upgrade_level": 12,
                    "requirements": {"strength": 12 if eid == SWORD else 24}},
               ]}}},)
        for eid, weight in WEIGHTS.items()
    }
    detail = SimpleNamespace(
        public_only=False, build_id="demo", _overlay_mode=True,
        _connection=SimpleNamespace(execute=lambda *_: [(eid,) for eid in ENTITIES]),
        detail_records_for_entities=lambda ids: {eid: records[eid] for eid in ids},
    )
    detail.matching_equipment_configurations = partial(
        DetailReadOnlyRepository.matching_equipment_configurations, detail,
    )
    return detail


def _prepare(query, *, detail=None, **kwargs):
    return prepare_query(
        SearchRequest(query, **kwargs), planner=QueryPlanner(mention_resolver=MentionResolver(entities=ENTITIES)),
        detail=detail or _detail(), retrievers={"structured": Gear()}, player_results_enabled=True,
        timing=SearchTiming(False),
    )


@pytest.mark.parametrize(("query", "ids"), [
    ("寒铁大剑，重量小于5", {SWORD}),
    ("Cold Iron Blade weight < 5", {SWORD}),
    ("玄武战锤，力量需求大于20", {HAMMER}),
    ("寒铁大剑与玄武战锤重量小于12", {SWORD, HAMMER}),
    ("寒铁大剑与玄武战锤重量小于5", {SWORD}),
    ("霜鸣+12", {OTHER}),
    ("Black Hammer at +12", {HAMMER}),
    ("查看寒铁大剑+12面板", {SWORD}),
    ("请问霜鸣＋１２的攻击力是多少？", {OTHER}),
    ("What are Black Hammer +12 stats?", {HAMMER}),
    ("What is the weight of Cold Iron Blade at +12?", {SWORD}),
    ("How much does Black Hammer +12 weigh?", {HAMMER}),
    ("寒铁大剑+12有多重？", {SWORD}),
    ("霜鸣+12的力量需求是多少", {OTHER}),
    ("寒铁大剑+12的魔力伤害", {SWORD}),
    ("Cold Iron Blade +12 magic damage", {SWORD}),
    ("Cold Iron Blade +12 fire attack power", {SWORD}),
])
def test_named_equipment_only_lists_verified_configurations_of_those_subjects(query, ids):
    result = _prepare(query)
    assert result.stopped is None and result.condition_only
    assert result.plan.request.allowed_entity_ids == ids
    assert set(result.configurations.rows) == ids
    assert result.conditions["equipment_subjects"]
    scope = next(c for c in result.conditions["applied"] if c["id"] == "equipment:subject")
    assert scope["label"].startswith("只核对") and scope["label_en"].startswith("Check only")


@pytest.mark.parametrize("query", [
    "玄武战锤，重量小于5", "Black Hammer weight < 5", "玄武战锤，力量需求小于20", "霜鸣+11",
])
def test_a_failed_condition_on_named_equipment_never_substitutes_another_item(query):
    result = _prepare(query)
    assert result.stopped == "configurations"
    assert not result.plan.request.allowed_entity_ids
    assert "可核实" in result.conditions["notices"][0]
    assert "verified configuration" in result.conditions["notices_en"][0]


@pytest.mark.parametrize("query", [
    "玄武战锤+12的属性", "玄武战锤+12面板", "玄武战锤+12怎么获得", "Black Hammer +12 stats",
    "Where can I find Black Hammer +12?", "Black Hammer +12.", "怎么获得玄武战锤+12",
])
def test_a_recorded_level_on_another_weapon_is_not_evidence_for_the_named_one(query):
    detail = _detail()
    item, = detail.detail_records_for_entities([HAMMER])[HAMMER]
    rows = item["computed"]["equipment"]["rows"]
    rows[:] = [dict(rows[0], upgrade_level=n) for n in (0, 10, 13)]
    result = _prepare(query, detail=detail)
    assert result.stopped == "configurations" and not result.plan.request.allowed_entity_ids
    assert result.conditions["equipment"] == {"upgrade_level": 12}
    assert {chip["id"] for chip in result.conditions["applied"]} >= {"equipment:subject", "equipment:level"}
    assert len(result.conditions["notices"]) == 1
    assert "+12" in result.conditions["notices"][-1] and "+12" in result.conditions["notices_en"][-1]
    retry = _prepare(query, detail=detail, ignored_conditions=("equipment:subject",))
    assert retry.plan.request.allowed_entity_ids == {SWORD, OTHER}
    rows.append(dict(rows[0], upgrade_level=12))
    hit = _prepare(query, detail=detail)
    assert hit.condition_only and hit.plan.request.allowed_entity_ids == {HAMMER}
    config, = hit.configurations.rows[HAMMER]
    assert config["upgrade_level"] == 12
    if "获得" in query or "find" in query:
        assert "获取时" in hit.conditions["notices"][0] and "acquisition" in hit.conditions["notices_en"][0]


@pytest.mark.parametrize("query", ["普通 寒铁大剑 +12面板", "Standard Cold Iron Blade at +12 stats"])
def test_panel_request_cannot_drop_an_affinity_or_manual_weight_limit(query):
    for bound, expected in ((3, frozenset()), (4, {SWORD})):
        result = _prepare(query, numeric_conditions=(NumericPredicate("weight", "between", 0, bound),))
        assert result.plan.request.allowed_entity_ids == expected
        assert result.conditions["equipment"] == {"upgrade_level": 12, "affinity": "standard"}


@pytest.mark.parametrize("query", ["玄武战锤+12能用什么战灰", "Black Hammer +12 with an unknown skill"])
def test_unresolved_question_about_a_specific_upgrade_cannot_match_other_weapons(query):
    result = _prepare(query)
    assert result.stopped == "conditions" and not result.configurations
    assert "分开查询" in result.conditions["issues"][0] and "separately" in result.conditions["issues_en"][0]
    retry = _prepare(query, ignored_conditions=("equipment:level",))
    assert not retry.conditions["issues"] and "equipment" not in retry.conditions


@pytest.mark.parametrize("kwargs", [
    {"filters": StructuredFilters(stat_field="weight", stat_max=5)},
    {"numeric_conditions": (NumericPredicate("weight", "lt", 5),)},
    {"condition_branches": ((NumericPredicate("weight", "lt", 5),),)},
])
def test_manual_numeric_constraints_apply_to_named_equipment(kwargs):
    assert _prepare("玄武战锤", **kwargs).stopped == "configurations"
    assert _prepare("寒铁大剑", **kwargs).plan.request.allowed_entity_ids == {SWORD}


@pytest.mark.parametrize("kwargs", [
    {"allowed_entity_ids": frozenset({OTHER})}, {"content_scope": "dlc"},
])
def test_equipment_never_escapes_selected_scope(kwargs):
    result = _prepare("寒铁大剑，重量小于5", **kwargs)
    assert result.stopped == "conditions" and not result.plan.request.allowed_entity_ids
    assert "outside" in result.conditions["notices_en"][0]


def test_drop_only_subject_keeps_numeric_clause_and_content_scope():
    query = "玄武战锤，重量小于5"
    result = _prepare(query, ignored_conditions=("equipment:subject",), content_scope="dlc")
    assert result.stopped is None and result.condition_only
    assert result.plan.request.allowed_entity_ids == {OTHER}
    assert "equipment_subjects" not in result.conditions
    assert all(c["id"] != "equipment:subject" for c in result.conditions["applied"])
    assert result.conditions["branches"][0][0]["field"] == "weight"


def test_identity_scope_can_match_an_eligible_sibling_but_form_scope_cannot():
    index = SimpleNamespace(
        eligible_entity_ids=lambda _: frozenset({"alt", OTHER}),
        entity_metadata=lambda eid: {"identity_id": "family" if eid in {SWORD, "alt"} else "another"},
    )
    request = SearchRequest("寒铁大剑")
    mention = dict(entity_ids=[SWORD], identity_ids=["family"], kind="identity")
    assert restrict_equipment_subjects(request, index, (SWORD,), (mention,)) == {"alt"}
    for mismatch in ({"kind": "form"}, {"identity_ids": ["another"]}, {"entity_ids": [OTHER]}):
        assert not restrict_equipment_subjects(request, index, (SWORD,), ({**mention, **mismatch},))


def test_exact_affinity_alias_cannot_expand_to_siblings_even_when_indexed_as_identity():
    members = {
        "main": dict(identity_id="family", identity_primary=True, form_id="affinity:standard"),
        "heavy": dict(identity_id="family", identity_primary=False, form_id="affinity:heavy"),
    }
    index = SimpleNamespace(eligible_entity_ids=lambda _: frozenset(members), entity_metadata=members.__getitem__)
    request = SearchRequest("厚重 寒铁大剑 +12")
    for eid, expected in (("heavy", {"heavy"}), ("main", {"main", "heavy"})):
        mention = dict(entity_ids=[eid], identity_ids=["family"], form_ids=[members[eid]["form_id"]], kind="identity")
        assert restrict_equipment_subjects(request, index, (eid,), (mention,)) == expected


def test_detail_rows_outside_the_request_cannot_expand_the_named_equipment():
    def rows(**kwargs):
        assert kwargs["entity_ids"] == {HAMMER}
        return {OTHER: ({"branches": [0]},)}, frozenset({OTHER})

    result = _prepare("玄武战锤，重量小于5", detail=SimpleNamespace(matching_equipment_configurations=rows))
    assert result.stopped == "configurations"

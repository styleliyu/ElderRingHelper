"""Only explicit search constraints require a matching structured source."""
from __future__ import annotations

import pytest

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.application.search_service import EvidenceView, ResultGroup, ResultView, SearchResponse
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import SearchRequest


WEIGHT = {"field": "weight", "operator": "lt", "value": 4}
STRENGTH = {"field": "requirements.strength", "operator": "gt", "value": 12}
ROUTE = {"method": "merchant", "price": {"operator": "le", "value": 500}, "prerequisite": True}


def _item(kind: str, key: str, entity: str = "one", **fact) -> EvidenceView:
    return EvidenceView(
        evidence_id=key, entity_id=entity, evidence_type=kind,
        structured_fact=fact or None, text=None if fact else "A fixture description.",
        source_refs=[{"source_id": "fixture"}], publicly_releasable=True,
    )


def _route(key: str, price: int, *, entity: str = "one", prerequisite: bool = True) -> EvidenceView:
    return _item(
        "acquisition", key, entity, acquisition_id=key, acquisition_type="merchant", location="Camp",
        requirements=[{"currency": "runes", "quantity": price}],
        prerequisites=[{"summary_zh": "凭证"}] if prerequisite else [],
    )


def _answer(*items, conditions=None, filters=None, configurations=None):
    row = ResultView(
        group_id="g", entity_id="one", entity_type="item", display_name="Fixture",
        score=1, channels=["fixture"], matched_fields=[], reasons=[], variants=[],
        evidence=list(items), matching_configurations=configurations or [],
    )
    source = SearchResponse(
        build_id="fixture", status="ok", request={"query": "fixture", "filters": filters or {}},
        query_plan={}, query_conditions=conditions or {}, total=1, group_totals={"item": 1},
        groups=[ResultGroup(name="item", total=1, results=[row])], weak_total=0, weak_results=[],
    )
    return AnswerService(FakeProvider()).answer_from_search_response(source)


def _blocked(result, reason: str) -> None:
    assert result.status == "insufficient_evidence"
    assert result.retrieval_diagnostics["answer_gate"]["reason"] == reason
    assert not result.generation_diagnostics["provider_invoked"]
    assert result.fallback["response"]["total"] == 1


@pytest.mark.parametrize("conditions", [{}, {"branches": []}, {"branches": [[], [WEIGHT]]}])
def test_navigation_metadata_alone_does_not_require_a_stat_or_route(conditions) -> None:
    result = _answer(_item("description", "d"), conditions=conditions, configurations=[{"context": "pve"}])
    assert result.status == "ok"


def test_explicit_numeric_query_with_only_detail_hints_and_prose_does_not_guess_a_stat() -> None:
    result = _answer(_item("description", "d"), conditions={"branches": [[WEIGHT]]},
                     configurations=[{"values": {"weight": 1}}])
    _blocked(result, "missing_configuration_evidence")


def test_configuration_conjunction_requires_one_row_but_alternatives_can_match_separately() -> None:
    items = (
        _item("stat", "a", stat_id="a", upgrade_level=0, weight=2, requirements={"strength": 10}),
        _item("stat", "b", stat_id="b", upgrade_level=1, weight=6, requirements={"strength": 16}),
    )
    _blocked(_answer(*items, conditions={"branches": [[WEIGHT, STRENGTH]]}), "missing_configuration_evidence")
    assert _answer(*items, conditions={"branches": [[WEIGHT], [STRENGTH]]}).status == "ok"


def test_selected_equipment_and_manual_bounds_apply_to_the_same_numeric_row() -> None:
    item = _item("stat", "s", stat_id="s", weight=3, affinity="steel", upgrade_level=0)
    bounds = {"stat_field": "weight", "stat_max": 4}
    matched = {"equipment": {"upgrade_level": 0}}
    assert _answer(item, filters=bounds, conditions=matched).status == "ok"
    _blocked(_answer(item, filters={**bounds, "stat_max": 2}), "missing_configuration_evidence")
    _blocked(_answer(item, conditions={"equipment": {"upgrade_level": 1}}), "missing_configuration_evidence")


def test_price_and_prerequisite_need_a_single_matching_route() -> None:
    result = _answer(_route("a", 300, prerequisite=False), _route("b", 600), conditions={"route": ROUTE})
    _blocked(result, "missing_acquisition_evidence")
    assert _answer(_route("b", 420), conditions={"route": ROUTE}).status == "ok"


def test_configuration_and_route_must_apply_to_the_same_item() -> None:
    item = _item("stat", "s", stat_id="s", weight=3)
    conditions = {"route": ROUTE, "branches": [[WEIGHT]]}
    result = _answer(item, _route("a", 400, entity="other"), conditions=conditions)
    _blocked(result, "disjoint_condition_owners")
    assert _answer(item, _route("b", 450), conditions=conditions).status == "ok"


def test_one_owner_cannot_bridge_a_version_change_between_stat_and_route() -> None:
    stat = _item("stat", "s", stat_id="s", weight=3)
    stat.game_version = "1"
    route = _route("a", 450)
    route.game_version = "2"
    conditions = {"route": ROUTE, "branches": [[WEIGHT]]}
    _blocked(_answer(stat, route, conditions=conditions), "disjoint_condition_versions")
    route.game_version = "1"
    assert _answer(stat, route, conditions=conditions).status == "ok"


def test_one_owner_cannot_bridge_different_configurations_on_a_route() -> None:
    stat = _item("stat", "s", stat_id="s", weight=3, upgrade_level=0)
    route = _route("a", 450)
    route.structured_fact["upgrade_level"] = 1
    conditions = {"route": ROUTE, "branches": [[WEIGHT]]}
    _blocked(_answer(stat, route, conditions=conditions), "disjoint_condition_scopes")
    route.structured_fact["upgrade_level"] = 0
    assert _answer(stat, route, conditions=conditions).status == "ok"


def test_context_and_zero_are_checked_even_on_a_single_unfolded_stat() -> None:
    stat = _item("stat", "s", stat_id="s", weight=3, context="pvp")
    _blocked(_answer(stat, conditions={"branches": [[WEIGHT]]}), "missing_configuration_evidence")
    missing = _item("stat", "s", stat_id="s", weight=3)
    _blocked(_answer(missing, conditions={"equipment": {"excluded_upgrade_level": 12}}),
             "missing_configuration_evidence")


@pytest.mark.parametrize("method", ["answer", "answer_with_retry"])
def test_in_process_answer_preserves_private_selection_and_checks_manual_predicates(method):
    original = SearchRequest(
        "fixture", numeric_conditions=(NumericPredicate("weight", "lt", 4),),
        condition_branches=((NumericPredicate("requirements.strength", "gt", 12),),),
        allowed_entity_ids=frozenset({"one"}), allow_local_descriptions=False, automatic_conditions=False,
    )
    seen = []

    class Reader:
        build_id = "fixture"

        def search(self, request):
            seen.append(request)
            row = ResultView(
                group_id="g", entity_id="one", entity_type="item", display_name="Fixture",
                score=1, channels=["fixture"], matched_fields=[], reasons=[], variants=[],
                evidence=[
                    _item("stat", "a", stat_id="a", weight=2, requirements={"strength": 10}),
                    _item("stat", "b", stat_id="b", weight=6, requirements={"strength": 16}),
                ],
            )
            return SearchResponse(
                build_id=self.build_id, status="ok", request={"query": request.query},
                query_plan={}, total=1, group_totals={"item": 1},
                groups=[ResultGroup(name="item", total=1, results=[row])], weak_total=0, weak_results=[],
            )

    result = getattr(AnswerService(FakeProvider(), search_service=Reader()), method)(original)
    assert seen == [original]
    _blocked(result, "missing_configuration_evidence")


def _replayed(request, *items, conditions=None):
    from elden_rag.application.search_service import SearchService

    row = ResultView(
        group_id="g", entity_id="one", entity_type="item", display_name="Fixture",
        score=1, channels=["fixture"], matched_fields=[], reasons=[], variants=[], evidence=list(items),
    )
    response = SearchResponse(
        build_id="fixture", status="ok", request=SearchService._request_dict(object(), request),
        query_plan={}, query_conditions=conditions or {}, total=1, group_totals={"item": 1},
        groups=[ResultGroup(name="item", total=1, results=[row])], weak_total=0, weak_results=[],
    )
    return AnswerService(FakeProvider()).answer_from_search_response(
        SearchResponse.model_validate_json(response.model_dump_json()),
    )


def test_wire_replay_keeps_manual_and_automatic_bounds_on_one_stat():
    request = SearchRequest(
        "fixture", numeric_conditions=(NumericPredicate("weight", "lt", 4),),
        condition_branches=((NumericPredicate("requirements.strength", "gt", 12),),
                            (NumericPredicate("requirements.faith", "gt", 15),)),
    )
    light = _item("stat", "a", stat_id="a", weight=2, requirements={"strength": 10}, upgrade_level=1)
    strong = _item("stat", "b", stat_id="b", weight=6, requirements={"strength": 16}, upgrade_level=2)
    _blocked(_replayed(request, light, strong), "missing_configuration_evidence")
    faith = _item("stat", "c", stat_id="c", weight=3, requirements={"faith": 16}, upgrade_level=2)
    assert _replayed(request, faith).status == "ok"
    _blocked(_replayed(request, faith, conditions={"branches": [[STRENGTH]]}), "missing_configuration_evidence")


def test_wire_replay_keeps_catalog_selection_for_explicit_acquisition_questions():
    request = SearchRequest("fixture", catalog_regions=("Limgrave",), catalog_acquisition_types=("merchant",))
    route = _route("a", 420)
    route.structured_fact["region"] = "Caelid"
    _blocked(_replayed(request, route, conditions={"route": ROUTE}), "missing_acquisition_evidence")
    route.structured_fact["region"] = "Limgrave"
    assert _replayed(request, route, conditions={"route": ROUTE}).status == "ok"


@pytest.mark.parametrize("kind", ["stat", "route", "pair"])
def test_generator_can_only_cite_the_proof_of_the_selected_conditions(kind):
    items = [_item("description", "intro")]
    conditions = {}
    expected = set()
    if kind != "route":
        conditions["branches"] = [[WEIGHT]]
        items.extend((_item("stat", "a", stat_id="a", weight=8, upgrade_level=0),
                      _item("stat", "b", stat_id="b", weight=3, upgrade_level=1)))
        expected.add("b")
    if kind != "stat":
        conditions["route"] = ROUTE
        items.extend((_route("cheap_but_locked_out", 400, prerequisite=False), _route("expensive", 690),
                      _route("shop", 420)))
        expected.add("shop")
    if kind == "pair":
        unpaired = _route("other_level", 410)
        unpaired.structured_fact["upgrade_level"] = 3
        items.append(unpaired)
    answer = _answer(*items, conditions=conditions)
    assert answer.status == "ok"
    assert {item.evidence_id for item in answer.evidence} == expected
    assert {eid for claim in answer.claims for eid in claim.evidence_ids} <= expected
    assert set(answer.retrieval_diagnostics["selected_evidence_ids"]) == expected


@pytest.mark.parametrize("weight", [None, False, "0", {}])
def test_unrecorded_value_is_not_numeric_proof_of_a_negative(weight):
    item = _item("stat", "s", weight=weight, stat_id="s")
    condition = {"branches": [[dict(WEIGHT, operator="not_gt")]]}
    _blocked(_answer(item, conditions=condition), "missing_configuration_evidence")
    item.structured_fact["weight"] = 0
    assert _answer(item, conditions=condition).status == "ok"


@pytest.mark.parametrize("clause", [
    [dict(WEIGHT, operator="approximately")], [dict(WEIGHT, value=True)], ["bad"], [None],
    [dict(WEIGHT, value="4")], [dict(WEIGHT, upper=False)], {"field": "weight"},
])
def test_invalid_numeric_wire_conditions_never_fall_back_to_unfiltered_generation(clause):
    _blocked(_answer(_item("stat", "s", stat_id="s", weight=0), conditions={"branches": [clause]}),
             "invalid_search_conditions")


@pytest.mark.parametrize("kind", ["route", "stat"])
@pytest.mark.parametrize("fault", [
    "revoked", "withdrawn", "review", "stale_source", "source_role", "wrong_member", "wrong_owner", "reused_key",
])
def test_unavailable_structured_row_does_not_reappear_in_offline_fallback(kind, fault):
    route = kind == "route"
    item = _route("a", 410) if route else _item("stat", "a", stat_id="a", weight=1)
    conditions = {"route": ROUTE} if route else {"branches": [[WEIGHT]]}
    item.source_refs[0]["source_id"] = "unavailable-proof"
    changes = {
        "revoked": {"revoked": True}, "withdrawn": {"withdrawn": True}, "review": {"reviewed": False},
        "stale_source": {"availability": "revoked"}, "source_role": {"uses": ["unknown"]},
        "wrong_member": {"member_id": "other"}, "wrong_owner": {"entity_id": "other"},
        "reused_key": {("acquisition_id" if route else "stat_id"): "other"},
    }
    target = item.source_refs[0] if fault in ("revoked", "stale_source", "source_role") else item.structured_fact
    target.update(changes[fault])
    result = _answer(item, conditions=conditions)
    assert result.status in {"no_evidence", "insufficient_evidence"}
    assert not result.generation_diagnostics["provider_invoked"]
    assert "unavailable-proof" not in result.model_dump_json()
    assert result.fallback["response"]["total"] == 0
    replacement = _route("b", 410) if route else _item("stat", "b", stat_id="b", weight=1)
    available = _answer(item, replacement, conditions=conditions)
    assert available.status == "ok"
    assert [e.evidence_id for e in available.evidence] == ["b"]
    assert "unavailable-proof" not in available.model_dump_json()


@pytest.mark.parametrize("permission, expected", [
    ({"uses": ["display"], "reviewed": True}, True),
    ({"uses": ["public"], "reviewed": True}, False),
    ({"uses": ["display"]}, False),
    ({"uses": ["local"], "reviewed": True}, False),
    ({"display_allowed": False}, False),
    ({"publicly_releasable": False}, False),
    ({"visibility": "local_only"}, False),
])
@pytest.mark.parametrize("target", ["fact", "source"])
def test_public_proof_checks_explicit_display_permissions_before_source_conversion(permission, expected, target):
    from types import SimpleNamespace

    stat = _item("stat", "s", stat_id="s", weight=2)
    (stat.source_refs[0] if target == "source" else stat.structured_fact).update(permission)
    row = ResultView(group_id="g", entity_id="one", entity_type="item", display_name="Example",
                     score=1, channels=["fixture"], matched_fields=[], reasons=[], variants=[], evidence=[stat])
    page = SearchResponse(
        build_id="fixture", status="ok", request={"query": "fixture"}, query_plan={},
        query_conditions={"branches": [[WEIGHT]]}, total=1, group_totals={"item": 1},
        groups=[ResultGroup(name="item", total=1, results=[row])], weak_total=0, weak_results=[],
    )
    service = SimpleNamespace(build_id="fixture", repository=SimpleNamespace(public_only=True))
    result = AnswerService(FakeProvider(), search_service=service).answer_from_search_response(page)
    assert result.generation_diagnostics["provider_invoked"] is expected
    if not expected:
        assert not result.evidence and not result.fallback["response"]["total"]


@pytest.mark.parametrize("conditions", [
    {"issues": ["incomplete threshold"]}, {"question": {"kind": "partial"}},
    {"question": {"kind": "clarify"}}, {"question": {"kind": "unsupported"}},
])
def test_incomplete_question_cannot_answer_from_only_one_resolved_part(conditions):
    _blocked(_answer(_item("description", "intro"), conditions=conditions), "incomplete_question")

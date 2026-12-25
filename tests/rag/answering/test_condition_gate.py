"""Only explicit search constraints require a matching structured source."""
from __future__ import annotations

import pytest

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.application.search_service import EvidenceView, ResultGroup, ResultView, SearchResponse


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

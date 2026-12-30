"""A formal, directed edge must survive the request, projection and offline answer boundary."""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import pytest

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.application.search_projection import structured_fact_for_evidence
from elden_rag.application.search_service import SearchService
from elden_rag.domain.search import EvidenceView, ResultGroup, ResultView, SearchResponse
from elden_rag.retrieval import QueryPlanner

EDGE = {
    "build_id": "synthetic", "relationship_id": "serves-1", "evidence_type": "relation",
    "source_entity_id": "a", "target_entity_id": "b", "directionality": "directed",
    "relationship_type": "serves", "certainty": "confirmed", "assertion_type": "direct_fact",
    "evidence": ["proof"], "source_refs": [{"kind": "fact", "source_id": "fixture", "revision": "r1"}],
}


def _lookup(*, incoming=False):
    owner, subject = ("a", "b") if incoming else ("b", "a")
    query = "谁效忠青隼" if incoming else "岚影效忠谁"
    role = "followers" if incoming else "allegiance"
    live = deepcopy(EDGE)
    reader = SimpleNamespace(
        public_only=False, build_id="synthetic", manifest={"active_build_id": "synthetic"},
        get_evidence_many=lambda ids: {key: live for key in ids if key == "serves-1"},
        find_alias_matches=lambda name, **_: [{"entity_id": eid} for eid in {"岚影": ["a"], "青隼": ["b"]}.get(name, ())],
    )
    hit = ResultView(
        group_id=owner, entity_id=owner, entity_type="character", display_name="Actor", score=1.0,
        channels=["structured"], matched_fields=["relationship"], reasons=[], variants=[],
        evidence=[EvidenceView(
            evidence_id="serves-1", entity_id=owner, evidence_type="relation",
            structured_fact=structured_fact_for_evidence(EDGE), source_refs=deepcopy(EDGE["source_refs"]),
        )],
    )
    response = SearchResponse(
        build_id="synthetic", status="ok", request={"query": query}, total=1, weak_total=0, weak_results=[],
        query_plan={"intent": "relationship", "diagnostics": {"relation_scope": {
            "role": role, "subject_ids": [subject],
        }}}, groups=[ResultGroup(name="character", total=1, results=[hit])], group_totals={"character": 1},
    )
    search = SearchService.__new__(SearchService)
    search.repository = reader
    search.planner = QueryPlanner()
    search.retrievers = {"structured": SimpleNamespace(repository=reader, entity_metadata=lambda eid: {})}
    service = AnswerService(FakeProvider(), search_service=search)
    return service, reader, live, SearchResponse.model_validate_json(response.model_dump_json())


@pytest.mark.parametrize("incoming", [True, False])
@pytest.mark.parametrize("removed", ["a", "b"])
def test_both_live_endpoints_are_required_even_when_the_edge_is_still_present(incoming, removed):
    service, reader, _, response = _lookup(incoming=incoming)
    owners = {key: {"entity_id": key, "build_id": "synthetic"} for key in ("a", "b")}
    calls = []
    reader.get_entities_many = lambda keys: calls.append(tuple(keys)) or {k: owners[k] for k in keys}
    owners[removed]["revoked"] = True
    rejected = service.answer_from_search_response(response)
    assert not rejected.generation_diagnostics["provider_invoked"]
    assert not rejected.evidence and not rejected.claims
    assert not rejected.retrieval_diagnostics.get("citation_targets")
    del owners[removed]["revoked"]
    calls.clear()
    assert service.answer_from_search_response(response).status == "ok"
    assert len(calls) == 1 and set(calls[0]) == {"a", "b"}


@pytest.mark.parametrize("incoming", [False, True])
def test_projected_direct_relationship_is_verified_without_mutating_search(incoming):
    service, _, live, response = _lookup(incoming=incoming)
    snapshot = response.model_dump_json()
    answer = service.answer_from_search_response(response)
    assert answer.status == "ok" and answer.generation_diagnostics["provider_invoked"]
    assert [item.evidence_id for item in answer.evidence] == ["serves-1"]
    assert answer.evidence[0].strength == "direct" and answer.evidence[0].entity_id == ("a" if incoming else "b")
    assert answer.claims[0].evidence_ids == ("serves-1",)
    assert response.model_dump_json() == snapshot
    live["revoked"] = True
    assert not service.answer_from_search_response(response).generation_diagnostics["provider_invoked"]
    del live["revoked"]
    assert service.answer_from_search_response(response).status == "ok"


@pytest.mark.parametrize("fault", [
    "swapped", "subject", "role", "withdrawn", "permission", "stale", "wrong_id", "other_result", "other_build",
    "wrong_source", "weak", "missing", "mixed", "no_proof", "source_disabled", "unreviewed", "foreign_title",
])
def test_replayed_relationship_cannot_claim_directness_or_change_direction(fault):
    service, reader, live, response = _lookup()
    row = response.groups[0].results[0]
    evidence = row.evidence[0]
    evidence.strength = "direct"
    scope = response.query_plan["diagnostics"]["relation_scope"]
    if fault == "subject":
        scope["subject_ids"] = ["unrelated"]
    elif fault == "role":
        scope["role"] = "followers"
    elif fault == "foreign_title":
        scope["target_title"] = "魔女"
    elif fault == "permission":
        reader.public_only = True
    elif fault == "stale":
        reader.manifest["active_build_id"] = "other"
    elif fault == "wrong_id":
        evidence.structured_fact["relationship_id"] = "other"
    elif fault == "other_result":
        row.entity_id = "unrelated"
    elif fault == "other_build":
        live["build_id"] = "other"
    elif fault == "wrong_source":
        evidence.source_refs[0]["revision"] = "outdated"
    elif fault == "missing":
        reader.get_evidence_many = lambda ids: {}
    elif fault == "mixed":
        row.evidence.append(EvidenceView(evidence_id="old", entity_id="b", evidence_type="chunk",
                                         text="Other story", source_refs=[{"source_id": "other"}]))
        row.evidence.remove(evidence)
    elif fault == "source_disabled":
        live["source_refs"][0]["withdrawn"] = True
    else:
        live.update({
            "swapped": {"source_entity_id": "b", "target_entity_id": "a"},
            "withdrawn": {"withdrawn": True}, "weak": {"certainty": "high"},
            "no_proof": {"evidence": []}, "unreviewed": {"reviewed": False},
        }[fault])
        evidence.structured_fact = structured_fact_for_evidence(live)
    answer = service.answer_from_search_response(response)
    assert answer.status in {"no_evidence", "insufficient_evidence"}
    assert not answer.generation_diagnostics["provider_invoked"]


@pytest.mark.parametrize("field", ["missing_scope", "target", "wrong_query", "missing_role", "negative"])
def test_detached_request_cannot_supply_an_unchecked_relationship(field):
    service, _, _, response = _lookup()
    response.groups[0].results[0].evidence[0].strength = "direct"
    scope = response.query_plan["diagnostics"]["relation_scope"]
    if field == "missing_scope":
        response.query_plan["diagnostics"].pop("relation_scope")
    elif field == "target":
        scope["requested_target_ids"] = ["c"]
    elif field == "missing_role":
        scope.pop("role")
    elif field == "negative":
        response.request["query"] = "岚影不效忠谁"
    else:
        response.request["query"] = "青隼效忠谁"
    result = service.answer_from_search_response(response)
    assert not result.generation_diagnostics["provider_invoked"]


@pytest.mark.parametrize("fault", ["cleared_plan", "swapped_reader", "removed", "revoked"])
def test_an_unverified_edge_is_unavailable_in_both_generation_and_fallback(fault):
    service, reader, live, response = _lookup()
    original = deepcopy(response)
    original_read = reader.get_evidence_many
    if fault == "cleared_plan":
        response.query_plan.clear()
        response.groups[0].results[0].evidence[0].strength = "direct"
    elif fault == "swapped_reader":
        def swap(keys):
            service.search_service.repository = deepcopy(reader)
            return original_read(keys)
        reader.get_evidence_many = swap
    elif fault == "removed":
        reader.get_evidence_many = lambda keys: {}
    else:
        live["revoked"] = True
    answer = service.answer_from_search_response(response)
    assert not answer.generation_diagnostics["provider_invoked"]
    assert answer.fallback["response"]["total"] == 0
    assert "serves-1" not in answer.model_dump_json()
    service.search_service.repository = reader
    reader.get_evidence_many = original_read
    live.pop("revoked", None)
    assert service.answer_from_search_response(original).status == "ok"

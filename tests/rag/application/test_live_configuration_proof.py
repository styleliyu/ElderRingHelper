"""Configuration provenance must remain current after serializing a search page."""
from copy import deepcopy

import pytest

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.application.configuration_evidence import attach_configuration_evidence
from elden_rag.application.configuration_search import ConfigurationQuery
from elden_rag.application.search_service import SearchService
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.search import SearchResponse
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.conditions import parse_conditions

from .test_configuration_evidence import _OWNER, _ROW, _SOURCE, _repositories, _search


@pytest.mark.parametrize("query", ["重量", "测试武器的重量", "测试武器需要多少力量"])
def test_current_configuration_and_its_owner_are_both_required_for_measurements(query):
    page, hit = _search(_ROW)
    page.request["query"] = query
    repo, detail, calls = _repositories()
    repo.manifest["active_build_id"] = repo.build_id
    attach_configuration_evidence(page, repo, detail)
    key = hit.evidence[0].evidence_id
    owner = {"entity_id": _OWNER, "build_id": repo.build_id, "withdrawn": True}
    repo.get_entities_many = lambda ids: {_OWNER: owner}
    replay = SearchResponse.model_validate_json(page.model_dump_json())
    with SearchService(repo, quest_projection_repository=detail, defer_retrieval=True) as search:
        search.serving_dataset_id = "demo"
        qa = AnswerService(FakeProvider(), search_service=search)
        refused = qa.answer_from_search_response(replay)
        assert not refused.generation_diagnostics["provider_invoked"] and not refused.evidence
        owner["withdrawn"] = False
        calls.clear()
        recovered = qa.answer_from_search_response(replay)
        assert recovered.status == "ok" and recovered.claims[0].evidence_ids == (key,)
        assert calls == [{_OWNER: [_ROW]}]
        detail.configuration_sources = lambda batch: {}
        assert not qa.answer_from_search_response(replay).generation_diagnostics["provider_invoked"]


@pytest.mark.parametrize("n, count", [(4, 8), (5, 4), (6, 2), (7, 1), (5, 5), (7, 8)])
def test_manual_choices_and_spoken_groups_share_the_expansion_limit(n, count):
    fields = ("力量", "灵巧", "重量", "信仰", "智力", "感应", "出血")
    query = "且".join(f"({key}小于4或{key}大于4)" for key in fields[:n]) + "的武器"
    parsed = parse_conditions(query)
    assert not parsed.issues and len(parsed.branches) == 2 ** n
    choices = tuple((NumericPredicate("weight", "lt", i + 5),) for i in range(count))
    request = SearchRequest(query, condition_branches=choices)
    if 2 ** n * count > 128:
        with pytest.raises(ValueError, match="分组过多"):
            ConfigurationQuery.from_request(request, parsed.as_dict())
    else:
        selected = ConfigurationQuery.from_request(request, parsed.as_dict())
        assert len(selected.branches) == 128
        assert selected.branches[-1] == (*parsed.branches[-1], *choices[-1])
        row, = selected.label_rows(({"branches": [127]},))
        assert row["branches"] == [2 ** n - 1] and row["manual_branches"] == [count - 1]


@pytest.mark.parametrize("change", [
    {"withdrawn": True}, {"revoked": True}, {"reviewed": False}, {"uses": ["display"]},
    {"member_id": "another"}, {"availability": "expired"},
])
def test_configuration_pointer_cannot_drop_raw_source_restrictions(change):
    response, hit = _search(_ROW)
    repo, detail, _ = _repositories(({**_SOURCE, **change},))
    attach_configuration_evidence(response, repo, detail)
    assert not hit.evidence and not hit.source_refs


@pytest.mark.parametrize("fault", ["changed", "retired", "empty", "misaligned", "read_error", "manifest", "during"])
def test_detached_config_is_rechecked_in_one_batch_without_cross_level_or_stale_fallback(fault):
    response, hit = _search(_ROW)
    response.query_conditions = {"equipment": {"upgrade_level": 0}, "branches": [
        [{"field": "weight", "operator": "lt", "value": 5}],
    ]}
    repo, detail, calls = _repositories()
    attach_configuration_evidence(response, repo, detail)
    key = hit.evidence[0].evidence_id
    hit.matching_configurations.extend(dict(_ROW, upgrade_level=i) for i in range(1, 10))
    page = SearchResponse.model_validate_json(response.model_dump_json())
    frozen = page.model_dump_json()
    lookup = detail.configuration_sources

    def altered(batch):
        result = deepcopy(lookup(batch))
        if fault == "retired":
            result[_OWNER][0][0]["revoked"] = True
        elif fault == "changed":
            result[_OWNER][0][0]["record_id"] = "changed"
        elif fault == "empty":
            return {}
        elif fault == "misaligned":
            result[_OWNER] += result[_OWNER]
        elif fault == "read_error":
            raise OSError("fixture unavailable")
        elif fault == "during":
            detail.manifest["revoked"] = True
        return result

    with SearchService(repo, quest_projection_repository=detail, defer_retrieval=True) as search:
        search.serving_dataset_id = "demo"
        answerer = AnswerService(FakeProvider(), search_service=search)
        detail.configuration_sources = altered
        if fault == "manifest":
            detail.manifest["rag_baseline"]["reviewed"] = False
        blocked = answerer.answer_from_search_response(page)
        assert blocked.status in {"no_evidence", "insufficient_evidence"}
        assert not blocked.generation_diagnostics["provider_invoked"]
        assert not blocked.evidence and not blocked.claims
        assert key not in blocked.model_dump_json()
        detail.configuration_sources = lookup
        detail.manifest["rag_baseline"].pop("reviewed", None)
        detail.manifest.pop("revoked", None)
        calls.clear()
        restored = answerer.answer_from_search_response(page)
        assert restored.status == "ok"
        assert restored.claims[0].evidence_ids == (key,)
        assert restored.retrieval_diagnostics["citation_targets"][key]["entity_id"] == _OWNER
        assert calls == [{_OWNER: [_ROW]}]
        assert page.model_dump_json() == frozen

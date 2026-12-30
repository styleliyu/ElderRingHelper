"""A weak-suggestions policy must not erase one independently verified exact name."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.domain.search import EvidenceView, ResultGroup, ResultView, SearchResponse
from elden_rag.retrieval import SearchRequest


def _example():
    def hit(owner):
        item = EvidenceView(
            evidence_id="e-" + owner, chunk_id="c-" + owner, entity_id=owner,
            evidence_type="chunk", text="原始记录" + owner, evidence_kind="original_text", strength="direct",
            source_refs=[{"source_id": "book", "record_ids": [owner], "revision": "first"}],
        )
        return ResultView(
            group_id=owner, entity_id=owner, entity_type="character",
            display_name="暮云" if owner == "one" else "暮云的守卫", score=1,
            channels=["exact"], hit_channels=["exact"], matched_fields=["alias"],
            reasons=[], variants=[{"entity_id": owner}], evidence=[item],
        )

    first, other = hit("one"), hit("other")
    first.variants.append({"entity_id": "form"})
    response = SearchResponse(
        build_id="release", status="ok", request={"query": "暮云"},
        query_plan={"intent": "exact_entity", "diagnostics": {"name_suggestions_only": True}},
        total=2, group_totals={"character": 2},
        groups=[ResultGroup(name="character", results=[first, other], total=2)],
        weak_total=1, weak_results=[other.model_copy(update={"hit_channels": ["fuzzy"]})],
    )
    owners = {key: dict(entity_id=key, entity_type="character", build_id="release",
                        identity_id="cloud" if key != "other" else "guard")
              for key in ("one", "form", "other")}
    aliases = [dict(entity_id=key, entity=owners[key], alias="暮云", alias_type="alias")
               for key in ("one", "form")]
    sources = {
        item.evidence_id: dict(
            evidence_type="chunk", build_id="release", entity_ids=[item.entity_id],
            evidence_id=item.evidence_id, chunk_id=item.chunk_id, text=item.text,
            source_refs=deepcopy(item.source_refs),
        ) for row in (first, other) for item in row.evidence
    }
    reader = SimpleNamespace(
        build_id="release", manifest={"active_build_id": "release"}, public_only=False,
        find_alias_matches=lambda query, *, limit: aliases[:limit] if query == "暮云" else (),
        get_evidence_many=lambda keys: {key: sources[key] for key in keys},
        get_entities_many=lambda keys: {key: owners[key] for key in keys},
    )
    service = SimpleNamespace(repository=reader, build_id="release")
    return response, service, aliases, sources


def _answer(response, service, **options):
    return AnswerService(FakeProvider(), search_service=service, **options).answer_from_search_response(response)


def _refusal(answer):
    assert answer.status in ("no_evidence", "insufficient_evidence")
    assert not answer.evidence and not answer.claims
    assert not answer.generation_diagnostics["provider_invoked"]
    assert "原始记录" not in answer.model_dump_json()


def test_exact_name_keeps_only_current_subject_and_rechecks_before_reuse():
    response, service, aliases, sources = _example()
    original = response.model_dump_json()
    for record in (aliases[0], sources["e-one"]):
        answer = _answer(response, service)
        assert answer.status == "ok"
        assert [item.evidence_id for item in answer.evidence] == ["e-one"]
        assert answer.claims[0].evidence_ids == ("e-one",)
        record["withdrawn"] = True
        _refusal(_answer(response, service))
        del record["withdrawn"]
    assert _answer(response, service).status == "ok"
    assert response.model_dump_json() == original


@pytest.mark.parametrize("fault", [
    "detached", "no_alias", "no_live_read", "unrelated", "fuzzy", "wrong_owner", "other_build",
    "changed_alias", "wrong_spelling", "ambiguous", "public", "remote", "not_direct", "stale_chunk",
])
def test_weak_suggestions_do_not_authorize_generation(fault):
    response, service, aliases, sources = _example()
    reader = service.repository
    first = response.groups[0].results[0]
    if fault == "detached":
        service = None
    elif fault == "no_alias":
        aliases.clear()
    elif fault == "no_live_read":
        del reader.get_evidence_many
    elif fault == "unrelated":
        aliases[1]["entity"]["identity_id"] = "stranger"
    elif fault == "fuzzy":
        first.hit_channels = ["fuzzy"]
    elif fault == "wrong_owner":
        first.evidence[0].entity_id = "form"
    elif fault == "other_build":
        aliases[0]["entity"]["build_id"] = "old"
    elif fault == "changed_alias":
        aliases[0]["entity_id"] = "form"
    elif fault == "wrong_spelling":
        aliases[0]["alias"] += "山"
    elif fault == "ambiguous":
        response.query_plan["intent"] = "ambiguous"
    elif fault == "public":
        reader.public_only = True
    elif fault == "not_direct":
        first.evidence[0].strength = "weak"
    elif fault == "stale_chunk":
        sources["e-one"]["build_id"] = "old"
    _refusal(_answer(response, service, remote=fault == "remote"))


def test_exact_alias_never_overrides_disabled_local_descriptions():
    response, service, _, _ = _example()
    service.search = lambda request: response
    answerer = AnswerService(FakeProvider(), search_service=service)
    _refusal(answerer.answer(SearchRequest("暮云", allow_local_descriptions=False)))
    response.request["allow_local_descriptions"] = False
    _refusal(_answer(response, service))

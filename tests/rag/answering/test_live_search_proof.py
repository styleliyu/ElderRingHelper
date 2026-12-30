"""A stored page is not permission to reuse withdrawn or substituted evidence."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from elden_rag.answering import AnswerService, FakeProvider, build_evidence_bundle
from elden_rag.domain.search import EvidenceView, ResultGroup, ResultPreview, ResultView, SearchResponse


def _example():
    item = EvidenceView(
        evidence_id="description-one", entity_id="one", evidence_type="chunk", chunk_id="ch-one",
        text="私有原句，只有合法的同一来源可以复述。",
        source_refs=[{"source_id": "text", "revision": "published", "record_ids": ["article"]}],
    )
    row = ResultView(group_id="one", entity_id="one", entity_type="talisman", display_name="苍叶护符",
                     channels=["exact"], hit_channels=["exact"], score=1, matched_fields=[], reasons=[],
                     variants=[{"entity_id": "one"}], evidence=[item])
    page = SearchResponse(build_id="sample", status="ok", request={"query": "苍叶护符的介绍"},
                          query_plan={"intent": "entity_detail"}, total=1, group_totals={"talisman": 1},
                          groups=[ResultGroup(name="talisman", total=1, results=[row])], weak_total=0, weak_results=[])
    row.preview = ResultPreview(text=item.text, kind="description", evidence_ids=[item.evidence_id])
    repo = SimpleNamespace(build_id="sample", public_only=False, manifest={"active_build_id": "sample"}, calls=[])
    repo.source = dict(evidence_id=item.evidence_id, entity_ids=["one"], build_id="sample", evidence_type="chunk",
                       chunk_id=item.chunk_id, text=item.text, sources=deepcopy(item.source_refs))
    repo.entity = dict(entity_id="one", build_id="sample", name_zh="苍叶护符")
    repo.get_entities_many = lambda keys: {"one": repo.entity}

    def read(keys):
        repo.calls.append(tuple(keys))
        return {item.evidence_id: repo.source} if repo.source else {}

    repo.get_evidence_many = read
    service = SimpleNamespace(repository=repo, build_id="sample", serving_dataset_id="demo")
    return page, repo, service


def _ask(page, service):
    answerer = AnswerService(FakeProvider(), search_service=service)
    return answerer.answer_from_search_response(SearchResponse.model_validate_json(page.model_dump_json()))


@pytest.mark.parametrize("area, key, value", [
    ("request", "condition_branches", [[]]),
    ("request", "condition_branches", [[], [{"field": "weight", "operator": "gt", "value": 7}]]),
    ("request", "condition_branches", {}),
    ("request", "numeric_conditions", [{"field": "weight", "operator": "lt", "value": 3}] * 31),
    ("request", "numeric_conditions", [{"field": "weight", "operator": "lt", "value": 3, "upper": 4}]),
    ("request", "filters", {"stat_field": "weight", "stat_max": True}),
    ("query_conditions", "branches", [[]] * 129),
    ("query_conditions", "branches", {}),
])
def test_invalid_serialized_groups_never_authorize_a_local_answer(area, key, value):
    page, _, service = _example()
    getattr(page, area)[key] = value
    result = _ask(page, service)
    assert result.status == "insufficient_evidence"
    assert result.retrieval_diagnostics["answer_gate"]["reason"] == "invalid_search_conditions"
    assert not result.generation_diagnostics["provider_invoked"]


def test_replayed_joint_expansion_cannot_exceed_the_live_search_limit():
    page, _, service = _example()
    page.request["condition_branches"] = [[{"field": "weight", "operator": "lt", "value": k}] for k in (4, 5)]
    page.query_conditions["branches"] = [[]] * 65
    result = _ask(page, service)
    assert result.retrieval_diagnostics["answer_gate"]["reason"] == "invalid_search_conditions"
    assert not result.generation_diagnostics["provider_invoked"]


def _refused(answer):
    assert answer.status in {"insufficient_evidence", "no_evidence"}
    assert not answer.generation_diagnostics["provider_invoked"]
    assert not answer.evidence and not answer.claims
    assert not answer.retrieval_diagnostics.get("citation_targets")
    assert "私有原句" not in answer.model_dump_json()


class _BothClaims(FakeProvider):
    def generate(self, bundle, *, timeout_seconds=None):
        assert set(bundle.evidence_ids) == {"stat", "acquisition"}
        statements = [("stat", "重量为 2。"), ("acquisition", "可在村口拾取。")]
        return self._json({
            "schema_version": 1, "status": "ok", "answer": "".join(text for _, text in statements),
            "claims": [{"schema_version": 1, "claim_id": "claim-" + key, "text": text,
                        "evidence_ids": [key], "confidence": "supported"} for key, text in statements],
        })


@pytest.mark.parametrize("fault", ["moved", "absent", "withdrawn", "same_key", "while_reading", "reader_error"])
@pytest.mark.parametrize("kind", ["acquisition", "stat", "both"])
def test_named_proofs_require_live_owner_even_if_the_selected_facts_are_unchanged(kind, fault):
    page, repo, service = _example()
    page.request["query"] = "苍叶护符的" + {"stat": "重量", "acquisition": "获取方式", "both": "重量和获取方式"}[kind]
    hit = page.groups[0].results[0]
    records = {}
    for key, fact in (("acquisition", {"acquisition_id": "acquisition", "acquisition_type": "pickup", "location": "村口"}),
                      ("stat", {"stat_id": "stat", "weight": 2, "context": "shared"})):
        if kind not in ("both", key):
            continue
        refs = [{"source_id": "active", "revision": "1"}]
        records[key] = dict(fact, build_id="sample", evidence_type=key, entity_id="one", source_refs=refs)
        hit.evidence.append(EvidenceView(evidence_id=key, entity_id="one", evidence_type=key,
                                         structured_fact=fact, source_refs=refs))
    facts, owners = [], []
    repo.get_evidence_many = lambda ids: facts.append(tuple(ids)) or records

    def altered(ids):
        if fault == "reader_error":
            raise OSError("failed lookup")
        if fault == "absent":
            return {}
        if fault == "while_reading":
            repo.manifest["revoked"] = True
        delta = {"moved": {"member_id": "other"}, "withdrawn": {"withdrawn": True},
                 "same_key": {"entity_id": "another"}}.get(fault, {})
        return {"one": {**repo.entity, **delta}}

    repo.get_entities_many = altered
    _refused(_ask(page, service))
    repo.manifest.pop("revoked", None)
    repo.get_entities_many = lambda ids: owners.append(tuple(ids)) or {"one": repo.entity}
    facts.clear()
    default = _ask(page, service)
    assert default.status == "ok"
    assert {e.evidence_id for e in default.evidence} == set(records)
    assert set(default.retrieval_diagnostics["citation_targets"]) == set(default.claims[0].evidence_ids)
    assert len(facts) == 1 and set(facts[0]) == set(records)
    assert owners == [("one",)]
    if kind != "both":
        return
    owners.clear()
    facts.clear()
    recovered = AnswerService(_BothClaims(), search_service=service).answer_from_search_response(
        SearchResponse.model_validate_json(page.model_dump_json()),
    )
    assert recovered.status == "ok"
    assert [claim.evidence_ids for claim in recovered.claims] == [("stat",), ("acquisition",)]
    assert set(recovered.retrieval_diagnostics["citation_targets"]) == set(records)
    assert all(target == {"entity_id": "one", "build_id": "sample", "dataset_id": "demo", "chunk_id": None}
               for target in recovered.retrieval_diagnostics["citation_targets"].values())
    assert len(facts) == 1 and set(facts[0]) == set(records)
    assert owners == [("one",)]


@pytest.mark.parametrize("fault", ["removed", "owner", "source", "body"])
def test_descriptive_item_cannot_use_a_route_after_its_identifying_description_disappears(fault):
    page, repo, service = _example()
    page.request["query"] = "想让精力回得更快，羽毛外形的护符应到什么地点寻找"
    page.query_conditions = {"description": page.request["query"]}
    hit = page.groups[0].results[0]
    hit.matched_fields = ["acquisition.description"]
    fact = {"acquisition_id": "route", "acquisition_type": "pickup", "location": "村口"}
    refs = [{"source_id": "active", "revision": "1"}]
    hit.evidence.append(EvidenceView(evidence_id="route", entity_id="one", evidence_type="acquisition",
                                    structured_fact=fact, source_refs=refs))
    route = dict(fact, build_id="sample", evidence_type="acquisition", entity_id="one", source_refs=refs)
    data = {"route": route, "description-one": deepcopy(repo.source)}
    repo.get_evidence_many = lambda ids: repo.calls.append(tuple(ids)) or {k: data[k] for k in ids if k in data}
    if fault == "removed":
        data.pop("description-one")
    elif fault == "owner":
        data["description-one"]["entity_ids"] = ["foreign"]
    elif fault == "source":
        data["description-one"]["sources"][0]["withdrawn"] = True
    else:
        data["description-one"]["text"] = "另一件物品"
    _refused(_ask(page, service))
    repo.calls.clear()
    data["description-one"] = repo.source
    restored = _ask(page, service)
    assert restored.status == "ok" and restored.claims[0].evidence_ids == ("route",)
    assert len(repo.calls) == 1 and set(repo.calls[0]) == {"route", "description-one"}


def test_detached_page_cites_the_live_chunk_and_links_only_the_current_owner():
    page, repo, service = _example()
    before = page.model_dump_json()
    result = _ask(page, service)
    assert result.status == "ok"
    assert result.claims[0].evidence_ids == ("description-one",)
    assert result.retrieval_diagnostics["citation_targets"] == {
        "description-one": {"entity_id": "one", "dataset_id": "demo", "chunk_id": "ch-one", "build_id": "sample"}
    }
    assert repo.calls == [("description-one",)]
    assert page.model_dump_json() == before


@pytest.mark.parametrize("fault", [
    "gone", "closed", "withdrawn", "member", "owner", "build", "revision", "chunk", "swapped", "content",
    "manifest", "disallowed", "entity", "after", "changed_service", "changed_dataset", "read_error",
])
def test_no_generation_or_fallback_before_live_check_then_same_page_recovers(fault):
    page, repo, service = _example()
    original = deepcopy(repo.source)
    read = repo.get_evidence_many
    if fault == "gone":
        repo.source = None
    elif fault == "closed":
        repo._closed = True
    elif fault == "manifest":
        repo.manifest["active_build_id"] = "foreign"
    elif fault == "entity":
        repo.entity["withdrawn"] = True
    elif fault in {"disallowed", "revision", "withdrawn"}:
        repo.source["sources"][0].update({
            "disallowed": {"uses": ["display"]}, "revision": {"revision": "r2"}, "withdrawn": {"revoked": True},
        }[fault])
    elif fault in {"after", "changed_service", "changed_dataset", "read_error"}:
        def changed(keys):
            result = read(keys)
            if fault == "read_error":
                raise OSError("reader not available")
            if fault == "after":
                repo.manifest["withdrawn"] = True
            elif fault == "changed_service":
                service.repository = SimpleNamespace(build_id=repo.build_id)
            else:
                service.serving_dataset_id = "other"
            return result

        repo.get_evidence_many = changed
    else:
        repo.source.update({
            "member": {"member_id": "two"}, "owner": {"entity_ids": ["two"]},
            "build": {"build_id": "older"}, "chunk": {"chunk_id": "other"},
            "swapped": {"evidence_id": "unrelated"}, "content": {"text": "another statement"},
        }[fault])
    _refused(_ask(page, service))
    repo.source, repo.get_evidence_many = original, read
    repo._closed = False
    repo.entity.pop("withdrawn", None)
    repo.manifest = {"active_build_id": repo.build_id}
    service.repository, service.serving_dataset_id = repo, "demo"
    assert _ask(page, service).status == "ok"


@pytest.mark.parametrize("where", ["hit_channels", "channels", "weak", "other_member", "suggestion_flag"])
def test_a_name_suggestion_or_another_result_is_not_answer_evidence(where):
    page, _, _ = _example()
    row = page.groups[0].results[0]
    if where == "weak":
        row.hit_channels = ["fuzzy"]
        page.weak_results = [row]
        page.groups = []
    elif where == "other_member":
        row.evidence[0].entity_id = "two"
    elif where == "suggestion_flag":
        page.query_plan["diagnostics"] = {"name_suggestions_only": True}
    else:
        row.hit_channels = []
        setattr(row, where, ["fuzzy"])
    _refused(_ask(page, None))


@pytest.mark.parametrize("fault", ["owner", "chunk", "source", "source_build", "second_list", "unavailable"])
def test_supplied_bundle_uses_the_same_owner_checks_as_a_detached_result(fault):
    page, repo, service = _example()
    bundle = build_evidence_bundle(page)
    repo.get_chunk = lambda key: repo.source
    original = deepcopy(repo.source)
    qa = AnswerService(FakeProvider(), search_service=service)
    assert qa.answer(bundle).status == "ok"
    if fault == "owner":
        repo.entity["withdrawn"] = True
    elif fault == "chunk":
        repo.source["owner_entity_id"] = "elsewhere"
    elif fault == "source":
        repo.source["sources"][0]["member_id"] = "elsewhere"
    elif fault == "source_build":
        repo.source["sources"][0]["build_id"] = "other"
    elif fault == "second_list":
        repo.source["source_refs"] = [{"withdrawn": True}]
    else:
        repo.get_entities_many = lambda ids: {}
    rejected = qa.answer(bundle)
    assert rejected.status == "retrieval_error"
    assert not rejected.generation_diagnostics["provider_invoked"]
    assert not rejected.claims and not rejected.evidence
    assert "私有原句" not in rejected.model_dump_json()
    repo.entity.pop("withdrawn", None)
    repo.get_entities_many = lambda ids: {"one": repo.entity}
    repo.source = original
    assert qa.answer(bundle).status == "ok"


@pytest.mark.parametrize("fault", ["none", "withdrawn", "reader", "dataset", "detail", "replacement"])
def test_timeout_retry_reuses_the_search_but_never_an_obsolete_source(fault):
    page, repo, service = _example()
    searches = []
    attempts = []
    service.search = lambda request: searches.append(request) or page

    class Flaky(FakeProvider):
        def generate(self, bundle, *, timeout_seconds=None):
            attempts.append(bundle.bundle_id)
            if len(attempts) == 1:
                if fault == "withdrawn":
                    repo.source["sources"][0]["revoked"] = True
                elif fault == "reader":
                    service.repository = deepcopy(repo)
                elif fault == "dataset":
                    service.serving_dataset_id = "unrelated"
                elif fault == "detail":
                    service.quest_projection_repository = SimpleNamespace(build_id="detached")
                elif fault == "replacement":
                    page.groups[0].results[0].evidence[0].text = repo.source["text"] = "different"
                return FakeProvider(mode="timeout").generate(bundle, timeout_seconds=timeout_seconds)
            return super().generate(bundle, timeout_seconds=timeout_seconds)

    result = AnswerService(Flaky(), search_service=service).answer_with_retry(page.request["query"], max_retries=2)
    assert len(searches) == 1
    if fault == "none":
        assert result.status == "ok" and len(attempts) == 2 and attempts[0] == attempts[1]
    else:
        assert len(attempts) == 1
        assert result.status == "retrieval_error" and not result.error.retryable
        assert not result.claims and not result.evidence and "私有原句" not in result.model_dump_json()

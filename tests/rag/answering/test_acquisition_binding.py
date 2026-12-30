"""Offline replay must not borrow an acquisition from an unrelated search result."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.domain.search import EvidenceView, ResultGroup, ResultView, SearchResponse


def _route(owner, method="merchant"):
    key = "route-" + owner
    return EvidenceView(
        evidence_id=key, entity_id=owner, evidence_type="acquisition",
        structured_fact=dict(acquisition_id=key, acquisition_type=method, location="North Camp", region="Limgrave"),
        source_refs=[dict(source_id="places", revision="r1", kind="fact")],
    )


def _hit(owner, name):
    return ResultView(
        group_id=owner, entity_id=owner, entity_type="talisman", display_name=name, score=1,
        channels=["bm25"], matched_fields=["text"], reasons=[], variants=[{"entity_id": owner}],
        evidence=[EvidenceView(
            evidence_id="description-" + owner, entity_id=owner, evidence_type="chunk", chunk_id="ch-" + owner,
            text="Fixture passage", source_refs=[{"source_id": "text"}],
        )],
    )


def _page(query):
    first, second = _hit("one", "苍叶护符"), _hit("two", "苍月护符")
    second.evidence.append(_route("two"))
    return SearchResponse(
        build_id="sample", status="ok", request={"query": query},
        query_plan={"intent": "entity_detail"}, query_conditions={"description": query},
        total=2, weak_total=0, weak_results=[], group_totals={"talisman": 2},
        groups=[ResultGroup(name="talisman", total=2, results=[first, second])],
    )


def _answer(page, reader=None):
    search = SimpleNamespace(repository=reader, build_id="sample") if reader else None
    return AnswerService(FakeProvider(), search_service=search).answer_from_search_response(
        SearchResponse.model_validate_json(page.model_dump_json()),
    )


def _blocked(answer):
    assert answer.status in {"insufficient_evidence", "no_evidence"}
    assert not answer.generation_diagnostics["provider_invoked"]
    assert not answer.claims


@pytest.mark.parametrize("question", [
    "苍叶护符怎么获取", "苍叶护符在哪里获得", "请问「苍叶护符」在哪买？", "怎么拿到苍叶护符",
    "苍叶护符的获取方式", "苍叶护符在哪里购买", "苍叶护符怎么买到",
])
def test_only_the_requested_item_can_authorize_its_answer(question):
    page = _page(question)
    _blocked(_answer(page))
    page.groups[0].results[0].evidence.append(_route("one"))
    answer = _answer(page)
    assert answer.status == "ok"
    assert [e.evidence_id for e in answer.evidence] == ["route-one"]
    assert answer.claims[0].evidence_ids == ("route-one",)


@pytest.mark.parametrize("fault", [
    "other_item", "merchant_not_pickup", "other_key", "other_member", "pending", "withdrawn",
    "source_revoked", "unsupported_region", "no_location", "weak_only", "homonym", "unknown_title",
])
def test_buy_question_cannot_cite_other_routes_or_unconfirmed_places(fault):
    page = _page("苍叶护符在哪里买")
    first, second = page.groups[0].results
    route = _route("one")
    first.evidence.append(route)
    if fault == "other_item":
        route.entity_id = "two"
    elif fault == "source_revoked":
        route.source_refs[0]["revoked"] = True
    elif fault == "weak_only":
        page.weak_results = [first]
        page.groups[0].results = [second]
    elif fault == "homonym":
        second.display_name = first.display_name
    elif fault == "unknown_title":
        page.request["query"] = "银风苍叶护符在哪里买"
    else:
        route.structured_fact.update({
            "merchant_not_pickup": {"acquisition_type": "pickup"},
            "other_key": {"acquisition_id": "route-two"}, "other_member": {"member_id": "two"},
            "pending": {"verification_status": "pending_region"}, "withdrawn": {"withdrawn": True},
            "unsupported_region": {"location": "North Camp (region unconfirmed)"}, "no_location": {"location": None},
        }[fault])
    _blocked(_answer(page))


def test_verified_descriptive_acquisition_requires_the_owner_marker_and_the_owners_description():
    page = _page("想让精力回得更快，羽毛外形的护符应到什么地点寻找")
    first, _ = page.groups[0].results
    first.evidence.append(_route("one", "pickup"))
    _blocked(_answer(page))
    first.matched_fields.append("acquisition.description")
    assert _answer(page).claims[0].evidence_ids == ("route-one",)
    first.evidence[0].entity_id = "two"
    _blocked(_answer(page))


@pytest.mark.parametrize("fault", ["revoked", "live_change", "location", "source", "edition", "owner", "failed_read"])
def test_live_reader_rechecks_a_detached_route_then_recovers(fault):
    page = _page("苍叶护符怎么获得")
    route = _route("one")
    page.groups[0].results[0].evidence.append(route)
    current = dict(route.structured_fact, evidence_type="acquisition", build_id="sample", entity_id="one",
                   source_refs=deepcopy(route.source_refs), verification_status="verified_item_id_with_derived_region")
    live = deepcopy(current)
    repo = SimpleNamespace(
        build_id="sample", manifest={"active_build_id": "sample"}, public_only=False,
        get_evidence_many=lambda keys: {"route-one": live},
    )
    assert _answer(page, repo).status == "ok"
    read = repo.get_evidence_many
    if fault == "live_change":
        def changed(keys):
            repo.manifest["revoked"] = True
            return read(keys)
        repo.get_evidence_many = changed
    elif fault == "failed_read":
        def fail(keys):
            raise OSError("unavailable")
        repo.get_evidence_many = fail
    elif fault == "source":
        live["source_refs"][0]["revision"] = "old"
    else:
        live.update({"revoked": {"revoked": True}, "location": {"location": "East Pass"},
                     "edition": {"build_id": "elsewhere"}, "owner": {"entity_id": "two"}}[fault])
    _blocked(_answer(page, repo))
    repo.manifest.pop("revoked", None)
    repo.get_evidence_many = read
    live = current
    assert _answer(page, repo).status == "ok"


@pytest.mark.parametrize("query", ["不存在的星辰护符", "虚构的星辰宝石剑", "杜撰的神秘战灰", "找不到的磁石长矛"])
def test_an_explicitly_unverified_title_cannot_use_an_unrelated_direct_chunk(query):
    _blocked(_answer(_page(query)))
    ordinary = _page("苍叶护符的效果")
    assert _answer(ordinary).status == "ok"


def _bounded_page():
    page = _page("苍叶护符在哪里买")
    row = page.groups[0].results[0]
    route = _route("one")
    route.game_version = "1"
    row.evidence.extend([route, EvidenceView(
        evidence_id="s", entity_id="one", evidence_type="stat", game_version="1",
        structured_fact={"stat_id": "s", "weight": 2, "upgrade_level": 0},
        source_refs=[{"source_id": "measurements"}],
    )])
    return page, route


@pytest.mark.parametrize("mode", ["numeric_conditions", "condition_branches", "branches", "equipment", "filters"])
def test_buy_question_and_stat_bounds_keep_both_proofs_on_one_member(mode):
    page, _ = _bounded_page()
    bound = {"field": "weight", "operator": "lt", "value": 4}
    if mode == "branches":
        page.query_conditions[mode] = [[bound]]
    elif mode == "equipment":
        page.query_conditions[mode] = {"upgrade_level": 0}
    elif mode == "filters":
        page.request[mode] = {"stat_field": "weight", "stat_max": 4}
    else:
        page.request[mode] = [bound] if mode == "numeric_conditions" else [[bound]]
    snapshot = page.model_dump_json()
    result = _answer(page)
    assert result.status == "ok"
    assert {item.evidence_id for item in result.evidence} == {"route-one", "s"}
    assert page.model_dump_json() == snapshot
    page.groups[0].results[0].evidence[-1].entity_id = "two"
    _blocked(_answer(page))


@pytest.mark.parametrize("fault", ["version", "upgrade", "catalog_region", "catalog_method"])
def test_buy_question_keeps_its_route_constraints_without_a_parsed_route(fault):
    page, route = _bounded_page()
    page.request["numeric_conditions"] = [{"field": "weight", "operator": "lt", "value": 4}]
    if fault == "version":
        route.game_version = "2"
    elif fault == "upgrade":
        route.structured_fact["upgrade_level"] = 5
    elif fault == "catalog_region":
        page.request["catalog_regions"] = ["Caelid"]
    else:
        page.request["catalog_acquisition_types"] = ["pickup"]
    _blocked(_answer(page))


@pytest.mark.parametrize("fault", ["swapped_reader", "revoked", "missing"])
def test_live_acquisition_read_failure_also_protects_local_fallback(fault):
    page = _page("苍叶护符在哪买")
    route = _route("one")
    page.groups[0].results[0].evidence.append(route)
    record = dict(route.structured_fact, evidence_type="acquisition", build_id="sample",
                  entity_id="one", source_refs=deepcopy(route.source_refs))
    reader = SimpleNamespace(build_id="sample", manifest={"active_build_id": "sample"}, public_only=False)
    search = SimpleNamespace(build_id="sample", repository=reader)

    def read(keys):
        if fault == "swapped_reader":
            search.repository = deepcopy(reader)
        if fault == "revoked":
            reader.manifest["withdrawn"] = True
        return {} if fault == "missing" else {"route-one": record}

    reader.get_evidence_many = read
    service = AnswerService(FakeProvider(), search_service=search)
    answer = service.answer_from_search_response(page)
    _blocked(answer)
    assert answer.fallback["response"]["total"] == 0
    assert "North Camp" not in answer.model_dump_json()
    reader.manifest.pop("withdrawn", None)
    search.repository = reader
    reader.get_evidence_many = lambda keys: {"route-one": record}
    assert service.answer_from_search_response(page).status == "ok"


@pytest.mark.parametrize("question, values", [
    ("苍叶护符的重量", {"weight": 0}),
    ("请问「苍叶护符」有多重？", {"weight": 2}),
    ("苍叶护符的力量需求是多少", {"requirements": {"strength": 12}}),
    ("苍叶护符的精力消耗", {"stamina_cost": 4}),
    ("苍叶护符的出血积累", {"status_buildup": {"bleed": 22}}),
    ("苍叶护符的重量和信仰需求", {"weight": 2, "requirements": {"faith": 10}}),
])
def test_named_measurements_cannot_be_proven_by_a_description_or_another_members_stat(question, values):
    page = _page(question)
    first, second = page.groups[0].results
    _blocked(_answer(page))
    stat = EvidenceView(evidence_id="s", entity_id="two", evidence_type="stat",
                        structured_fact={"stat_id": "s", **values}, source_refs=[{"source_id": "fixture"}])
    second.evidence.append(stat)
    _blocked(_answer(page))
    second.evidence.remove(stat)
    stat.entity_id = "one"
    first.evidence.append(stat)
    answer = _answer(page)
    assert answer.status == "ok" and [e.evidence_id for e in answer.evidence] == ["s"]
    stat.structured_fact.update({key: False for key in values})
    _blocked(_answer(page))


@pytest.mark.parametrize("query", [
    "苍叶护符的重量和掉落地点", "苍叶护符的获取方式和重量", "苍叶护符的重量和获取方式",
])
def test_named_measurement_and_route_need_both_current_records(query):
    page, route = _bounded_page()
    page.request["query"] = query
    page.query_plan["intent"] = "acquisition"
    row = page.groups[0].results[0]
    if "掉落" in query:
        _blocked(_answer(page))
        route.structured_fact["acquisition_type"] = "enemy_drop"
    answer = _answer(page)
    assert answer.status == "ok"
    assert {e.evidence_id for e in answer.evidence} == {"route-one", "s"}
    current = {item.evidence_id: dict(item.structured_fact, build_id="sample", entity_id="one",
                                      evidence_type=item.evidence_type, game_version=item.game_version,
                                      source_refs=deepcopy(item.source_refs)) for item in row.evidence[1:]}
    seen = []

    def read(keys):
        seen.append(tuple(keys))
        return current

    reader = SimpleNamespace(
        build_id="sample", public_only=False, manifest={"active_build_id": "sample"}, get_evidence_many=read,
    )
    assert _answer(page, reader).status == "ok"
    assert len(seen) == 1 and set(seen[0]) == {"route-one", "s"}
    current["s"]["weight"] = 6
    _blocked(_answer(page, reader))
    current["s"]["weight"] = 2
    assert _answer(page, reader).status == "ok"
    row.evidence.pop()
    _blocked(_answer(page))


@pytest.mark.parametrize("request_text", ["苍叶护符在哪里", "苍叶护符的掉落地点"])
def test_short_acquisition_location_has_to_be_sourced_on_the_named_member(request_text):
    page = _page(request_text)
    page.query_plan["intent"] = "acquisition"
    _blocked(_answer(page))
    page.groups[0].results[0].evidence.append(_route("one", "enemy_drop"))
    assert _answer(page).claims[0].evidence_ids == ("route-one",)


def test_local_descriptive_matching_cannot_authorize_a_disabled_description():
    page = _page("想让精力回得更快，羽毛外形的护符应到什么地点寻找")
    first, _ = page.groups[0].results
    first.evidence.append(_route("one", "pickup"))
    first.matched_fields.append("acquisition.description")
    page.request["allow_local_descriptions"] = False
    _blocked(_answer(page))


@pytest.mark.parametrize("query, expected", [
    ("焰星短刃的重量", None),
    ("焰星短刃的重量和掉落地点", None),
    ("焰星短刃的获取方式和重量", None),
    ("焰星短刃的掉落地点", None),
    ("焰星短刃在哪里", "demo:acquisition:ember-blade"),
    ("焰星短刃怎么获得", "demo:acquisition:ember-blade"),
    ("焰星短刃的介绍", "demo:evidence:ember-blade"),
])
def test_offline_synthetic_item_replay_rejects_an_incomplete_answer(query, expected):
    from elden_rag.application import SearchService
    from elden_rag.retrieval import SearchRequest
    from elden_rag.storage import ReadOnlyRepository

    manifest = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(manifest) as repo, SearchService(repo) as service:
        page = service.search(SearchRequest(query))
        assert page.status == "ok" and page.groups[0].results[0].evidence
        replay = SearchResponse.model_validate_json(page.model_dump_json())
        answer = AnswerService(FakeProvider(), search_service=service).answer_from_search_response(replay)
        if expected is None:
            _blocked(answer)
            assert not answer.evidence and not answer.fallback["response"]["total"]
        else:
            assert answer.status == "ok" and answer.claims[0].evidence_ids == (expected,)


def test_named_fields_need_one_configuration_with_all_the_measurements():
    page, _ = _bounded_page()
    page.request["query"] = "苍叶护符的重量和灵巧需求"
    row = page.groups[0].results[0]
    stat = row.evidence[-1]
    next_stat = stat.model_copy(deep=True)
    next_stat.evidence_id = "s+1"
    next_stat.structured_fact = {"stat_id": "s+1", "upgrade_level": 1, "requirements": {"dexterity": 11}}
    row.evidence.append(next_stat)
    _blocked(_answer(page))
    next_stat.structured_fact["weight"] = 3
    assert [e.evidence_id for e in _answer(page).evidence] == ["s+1"]
    next_stat.structured_fact["requirements"]["dexterity"] = False
    _blocked(_answer(page))


@pytest.mark.parametrize("question", [
    "苍叶护符要多少力量", "苍叶护符需要多少点力气", "苍叶护符力量要求是多少",
])
def test_question_about_points_requires_the_named_requirement(question):
    page, _ = _bounded_page()
    page.request["query"] = question
    _blocked(_answer(page))
    page.groups[0].results[0].evidence[-1].structured_fact["requirements"] = {"strength": 10}
    assert _answer(page).claims[0].evidence_ids == ("s",)


@pytest.mark.parametrize("question", [
    "苍叶护符有多重，怎么获得", "苍叶护符在哪里，重量是多少", "苍叶护符的重量以及获取方式",
])
def test_question_with_explicit_place_and_measurement_can_keep_the_complete_pair(question):
    page, _ = _bounded_page()
    page.request["query"] = question
    page.query_plan["intent"] = "acquisition"
    answer = _answer(page)
    assert answer.status == "ok"
    assert {e.evidence_id for e in answer.evidence} == {"s", "route-one"}
    page.groups[0].results[0].evidence.pop()
    _blocked(_answer(page))


@pytest.mark.parametrize("question", [
    "苍叶护符应该怎么获得", "苍叶护符，怎么获取", "苍叶护符要如何获得",
])
def test_named_acquisition_keeps_its_original_question_frame(question):
    page, _ = _bounded_page()
    page.request["query"] = question
    assert [e.evidence_id for e in _answer(page).evidence] == ["route-one"]


@pytest.mark.parametrize("suffix, keys", [
    ("的重量", {"s"}), ("的重量多少和获取方式", {"s", "route-one"}),
    ("的重量和在哪里获得", {"s", "route-one"}), ("在哪里获得以及有多重", {"s", "route-one"}),
])
def test_property_phrasing_must_not_rewrite_the_title(suffix, keys):
    page, _ = _bounded_page()
    page.groups[0].results[0].display_name = "力量要求护符"
    page.request["query"] = "力量要求护符" + suffix
    answer = _answer(page)
    assert answer.status == "ok" and {item.evidence_id for item in answer.evidence} == keys
